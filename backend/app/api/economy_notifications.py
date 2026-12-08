"""Independent Discord notification settings for the points economy."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.app.api.auth_dependencies import require_owner_or_admin
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.services.audit_service import record_audit_log
from backend.app.services.economy_rewards import load_rules
router = APIRouter(prefix='/points-shop', tags=['Economy Notifications'])
# Independent Discord destinations for automatic points and successful purchases.
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.streamer import Streamer
from backend.app.services.shop_notifications import DEFAULTS as NOTICE_DEFAULTS, config_for, validate_template
from typing import Literal


class RewardNoticeSettings(BaseModel):
    enabled: bool
    channel_id: str = Field(default='', max_length=20)
    message_template: str = Field(default='', max_length=500)


@router.get('/notifications')
def get_reward_notice_settings(account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    result = {}
    for kind, default in NOTICE_DEFAULTS.items():
        row = config_for(db, account.streamer_id, kind)
        result[kind] = {'enabled': bool(row and row.enabled), 'channel_id': row.channel_id if row else '',
            'message_template': row.message_template if row else default}
    return {'settings': result, 'reward_interval_seconds': load_rules(db, account.streamer_id).chat_interval_seconds}


@router.get('/notification-channels')
async def get_reward_notice_channels(account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    from backend.app.api.giveaways import get_discord_notification_channels
    return await get_discord_notification_channels(account=account, db=db)


@router.put('/notifications/{kind}')
def set_reward_notice_settings(kind: Literal['points_rewards','shop_purchase'], payload: RewardNoticeSettings,
        account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    channel = payload.channel_id.strip()
    if channel and (not channel.isascii() or not channel.isdigit() or not 17 <= len(channel) <= 20):
        raise HTTPException(400, 'Select a valid Discord channel.')
    try:
        template = validate_template(kind, payload.message_template)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    streamer = db.query(Streamer).filter_by(id=account.streamer_id).with_for_update().one()
    if payload.enabled and (not channel or not streamer.discord_guild_id):
        raise HTTPException(400, 'Configure a Discord server and channel first.')
    row = config_for(db, streamer.id, kind, lock=True)
    before = {'enabled': row.enabled, 'channel_id': row.channel_id, 'message_template': row.message_template} if row else None
    before_guild = row.guild_id if row is not None else None
    if row is None:
        row = DiscordNotification(streamer_id=streamer.id, event_type=kind)
        db.add(row)
    row.guild_id = streamer.discord_guild_id or ''
    row.channel_id = channel
    row.enabled = payload.enabled
    row.message_template = template
    after = {'enabled': row.enabled, 'channel_id': channel, 'message_template': template}
    # An identical repeat save is not a configuration change. Preserve all
    # first saves, actual changes, and changes of the destination guild.
    if before != after or before_guild != row.guild_id:
        record_audit_log(db, streamer_id=streamer.id, actor_role=account.role,
            action='economy_notification_updated', target_type='discord_notification', target_id=kind,
            before_data=before, after_data=after, source='dashboard')
    db.commit()
    return {'success': True}


@router.get('/notification-deliveries')
def economy_notice_deliveries(account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    from backend.app.models.notification_delivery import NotificationDelivery
    rows = db.query(NotificationDelivery).filter(NotificationDelivery.streamer_id==account.streamer_id,
        NotificationDelivery.event_type.in_(tuple(NOTICE_DEFAULTS))).order_by(NotificationDelivery.id.desc()).limit(20).all()
    return {'deliveries':[{'id':r.id,'event_type':r.event_type,'status':r.status,'created_at':r.created_at,
        'content':r.message_content,'attempts':r.attempts} for r in rows]}
