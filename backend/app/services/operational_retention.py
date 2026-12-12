"""Conservative rolling retention. Never remove financial or draw evidence."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import or_
from backend.app.models.streamer import Streamer
from backend.app.models.slot_queue import SlotRequest
from backend.app.models.giveaway import Giveaway
from backend.app.models.giveaway_entry import GiveawayEntry
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.system_setting import SystemSetting
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.audit_log import AuditLog

DAYS = 30
OWNER_ROUTINE = ('platform_community_intelligence_viewed','platform_community_intelligence_member_viewed','platform_community_intelligence_compared','platform_database_records_viewed','platform_login_security_viewed','platform_registration_security_viewed')
ROUTINE = ('slot_request_renamed', 'slot_request_completed', 'slot_request_removed', 'slot_request_added')


def cleanup_operational(db, now=None):
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=DAYS)
    counts = dict(slots=0, giveaways=0, entries=0, archived_drawn=0, logs=0, deliveries=0)
    # Serialize against slot submission and giveaway drawing, which use this same lock.
    tenants = [x[0] for x in db.query(Streamer.id).order_by(Streamer.id).all()]
    for tenant in tenants:
        db.query(Streamer).filter_by(id=tenant).with_for_update().one()
        slots = db.query(SlotRequest).filter(SlotRequest.streamer_id == tenant,
            SlotRequest.status.in_(['completed','removed']), SlotRequest.completed_at < cutoff).all()
        for slot in slots:
            # Retain terminal rows if deleting them could expose an older pending request
            # as the newest one and change the member's cooldown behavior.
            if db.query(SlotRequest.id).filter_by(streamer_id=tenant,user_id=slot.user_id,status='pending').first():
                continue
            delivery = db.query(NotificationDelivery).filter_by(streamer_id=tenant,
                event_type='slot_request',idempotency_key=f'slot_request:{slot.id}').first()
            if delivery is not None:
                if delivery.status != 'sent' or delivery.delivered_at is None:
                    continue
                # SQL comparison avoids naive/aware datetime differences across databases.
                if not db.query(NotificationDelivery.id).filter(NotificationDelivery.id==delivery.id,
                    NotificationDelivery.delivered_at < cutoff).first():
                    continue
                db.delete(delivery)
                counts['deliveries'] += 1
            db.delete(slot)
            counts['slots'] += 1
        # Preserve all financial, security and configuration logs and the latest random pick.
        counts['logs'] += db.query(AuditLog).filter(AuditLog.streamer_id==tenant,
            AuditLog.action.in_(ROUTINE), AuditLog.created_at < cutoff).delete(synchronize_session=False)
        giveaways = db.query(Giveaway).filter(Giveaway.streamer_id==tenant,
            Giveaway.is_active.is_(False),Giveaway.ended_at < cutoff).with_for_update().all()
        for giveaway in giveaways:
            gid = giveaway.id
            # A malformed cross-tenant reference is a reason to retain, never to delete.
            if db.query(GiveawayEntry.id).filter(GiveawayEntry.giveaway_id==gid,GiveawayEntry.streamer_id!=tenant).first():
                continue
            draws = db.query(GiveawayDraw).filter_by(giveaway_id=gid).all()
            if any(d.streamer_id != tenant for d in draws):
                continue
            claims = db.query(SystemSetting).filter(SystemSetting.streamer_id==tenant,
                SystemSetting.category=='giveaway_claim',SystemSetting.value['giveaway_id'].as_integer()==gid).all()
            if draws:
                # Draws, snapshots, entries, claims and request idempotency evidence stay intact.
                # Hide only fully settled histories with confirmed delivery (or dismissed claims).
                if db.query(GiveawayDraw.id).filter(GiveawayDraw.giveaway_id==gid,GiveawayDraw.drawn_at>=cutoff).first():
                    continue
                by_key = {c.key:c for c in claims}
                settled = bool(claims)
                for draw in draws:
                    if not draw.winners: settled=False
                    for winner in draw.winners or []:
                        key=f"{draw.id}:{winner.get('user_id')}"
                        claim=by_key.get(key)
                        if claim is None or not isinstance(claim.value,dict):
                            settled=False; continue
                        status=claim.value.get('status')
                        if status=='dismissed': continue
                        if status!='paid_recorded' or not db.query(NotificationDelivery.id).filter(
                            NotificationDelivery.streamer_id==tenant,NotificationDelivery.event_type=='giveaway_payout',
                            NotificationDelivery.idempotency_key==f'giveaway-payout:{key}',
                            NotificationDelivery.status=='sent',NotificationDelivery.delivered_at<cutoff).first():
                            settled=False
                if not settled or any((c.value or {}).get('status') not in ('dismissed','paid_recorded') for c in claims):
                    continue
                if not db.query(SystemSetting.id).filter_by(streamer_id=tenant,category='giveaway_history_hidden',key=str(gid)).first():
                    db.add(SystemSetting(streamer_id=tenant,category='giveaway_history_hidden',key=str(gid),
                        value={'hidden':True},description='30-day operational retention; draw and payout evidence preserved.'))
                    counts['archived_drawn'] += 1
                continue
            if claims or giveaway.winner_user_id is not None or giveaway.winner_rainbet_username is not None:
                continue
            counts['entries'] += db.query(GiveawayEntry).filter_by(streamer_id=tenant,giveaway_id=gid).delete(synchronize_session=False)
            db.query(SystemSetting).filter(SystemSetting.streamer_id==tenant,or_(
                (SystemSetting.category.in_(['giveaway_control','giveaway_history_hidden'])) & (SystemSetting.key==str(gid)),
                (SystemSetting.category=='giveaway_engine') & (SystemSetting.key==f'draw:{gid}'))).delete(synchronize_session=False)
            db.delete(giveaway)
            counts['giveaways'] += 1
        db.flush()
    counts['logs'] += db.query(AuditLog).filter(AuditLog.action.in_(OWNER_ROUTINE), AuditLog.created_at < cutoff).delete(synchronize_session=False)
    db.commit()
    return counts
