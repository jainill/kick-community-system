from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from decimal import Decimal
from backend.app.services.giveaway_claim_service import create_draw_claims, list_claims, save_payout, override_expired_claim, list_prize_history, dismiss_expired_claim
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime, timezone
from backend.app.services.audit_service import record_audit_log

from backend.app.database.dependencies import get_db
from backend.app.api.auth_dependencies import require_owner_or_admin, require_roles

# Live operations for trusted streamer moderators; financial/settings actions stay restricted.
require_operational_roles = require_roles("owner", "admin", "moderator")
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.giveaway import Giveaway
from backend.app.models.giveaway_entry import GiveawayEntry
from backend.app.models.user import User
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.system_setting import SystemSetting
from backend.app.models.streamer import Streamer
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.services import giveaway_engine
from backend.app.services.giveaway_service import (
    configure_giveaway,
    clear_queue,
    draw_giveaway_winner,
    giveaway_control,
    update_giveaway_control,
)

router = APIRouter(prefix="/giveaways", tags=["Giveaways"])


class GiveawayConfiguration(BaseModel):
    keyword: str = Field(min_length=1, max_length=100)


class GiveawayDrawRequest(BaseModel):
    winner_count: int = Field(default=1, ge=1, le=1)
    request_id: str | None = Field(default=None, min_length=16, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    expected_previous_draw_id: int | None = Field(default=None,ge=0)


class GiveawayPauseRequest(BaseModel):
    paused: bool



@router.post("")
def start_giveaway(
    data: GiveawayConfiguration,
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    try:
        giveaway = configure_giveaway(db, account.streamer_id, data.keyword, commit=False)
        record_audit_log(db,streamer_id=account.streamer_id,action="giveaway_keyword_saved",actor_role=account.role,target_type="giveaway",target_id=giveaway.id,after_data={"keyword":giveaway.keyword},source="dashboard")
        db.commit()
        return {
            "success": True,
            "message": "Giveaway keyword saved.",
            "giveaway_id": giveaway.id,
            "keyword": giveaway.keyword,
            "is_active": giveaway.is_active,
        }
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/active")
def get_active_giveaway(
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    giveaway = db.query(Giveaway).filter(
        Giveaway.streamer_id == account.streamer_id,
        Giveaway.is_active.is_(True),
    ).order_by(Giveaway.id.desc()).first()

    if giveaway is None:
        last=db.query(Giveaway).filter_by(streamer_id=account.streamer_id).order_by(Giveaway.id.desc()).first()
        return {"active": False, "giveaway": None,"saved_keyword":last.keyword if last else None}

    count = db.query(GiveawayEntry).filter(
        GiveawayEntry.streamer_id == account.streamer_id,
        GiveawayEntry.giveaway_id == giveaway.id,
        GiveawayEntry.user_id.isnot(None),
    ).count()

    return {
        "active": True,
        "giveaway": {
            "id": giveaway.id,
            "keyword": giveaway.keyword,
            "created_at": giveaway.created_at,
            "entry_count": count,
            "latest_draw_id": db.query(func.max(GiveawayDraw.id)).filter_by(streamer_id=account.streamer_id,giveaway_id=giveaway.id).scalar() or 0,
            "control": giveaway_control(db, account.streamer_id, giveaway.id),
        },
    }



@router.get("/history")
def get_giveaway_history(
    include_draws: bool = False,
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    giveaways = db.query(Giveaway).filter(
        Giveaway.streamer_id == account.streamer_id,
    ).order_by(Giveaway.id.desc()).limit(100).all()

    hidden_ids = {
        setting.key
        for setting in db.query(SystemSetting).filter(
            SystemSetting.streamer_id == account.streamer_id,
            SystemSetting.category == "giveaway_history_hidden",
        ).all()
    }
    results = []
    ids=[g.id for g in giveaways if str(g.id) not in hidden_ids]
    draw_summaries = {gid:(count,latest) for gid,count,latest in db.query(GiveawayDraw.giveaway_id,func.count(GiveawayDraw.id),func.max(GiveawayDraw.id)).filter(GiveawayDraw.streamer_id==account.streamer_id,GiveawayDraw.giveaway_id.in_(ids)).group_by(GiveawayDraw.giveaway_id).all()} if ids else {}
    draws_by_queue={}
    if ids and include_draws:
        for draw in db.query(GiveawayDraw).filter(GiveawayDraw.streamer_id==account.streamer_id,GiveawayDraw.giveaway_id.in_(ids)).order_by(GiveawayDraw.id.desc()).all():
            draws_by_queue.setdefault(draw.giveaway_id,[]).append(draw)

    for giveaway in giveaways:
        if str(giveaway.id) in hidden_ids:
            continue
        entry_count = db.query(GiveawayEntry).filter(
            GiveawayEntry.giveaway_id == giveaway.id,
            GiveawayEntry.streamer_id == account.streamer_id,
        ).count()

        draws = draws_by_queue.get(giveaway.id,[])
        results.append({
            "winner_records": [{"draw_id": d.id, "draw_method": d.draw_method, "drawn_at": d.drawn_at,
                                "winners": d.winners} for d in draws],
            "id": giveaway.id,
            "keyword": giveaway.keyword,
            "is_active": giveaway.is_active,
            "winner_user_id": giveaway.winner_user_id,
            "winner_rainbet_username": giveaway.winner_rainbet_username,
            "entry_count": entry_count,
            "created_at": giveaway.created_at,
            "ended_at": giveaway.ended_at,
            "draw_count": draw_summaries.get(giveaway.id,(0,0))[0],
            "latest_draw_id": draw_summaries.get(giveaway.id,(0,0))[1],
        })

    return {
        "success": True,
        "total": len(results),
        "giveaways": results,
    }


@router.post("/{giveaway_id}/end")
def end_giveaway(
    giveaway_id: int,
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    giveaway_engine.lock_streamer(db, account.streamer_id)
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id,
        Giveaway.streamer_id == account.streamer_id,
        Giveaway.is_active.is_(True),
    ).first()

    if giveaway is None:
        raise HTTPException(
            status_code=404,
            detail="Active giveaway not found.",
        )

    giveaway.is_active = False
    giveaway.ended_at = datetime.now(timezone.utc)

    record_audit_log(
        db,
        streamer_id=account.streamer_id,
        action="giveaway_ended",
        actor_role=account.role,
        target_type="giveaway",
        target_id=giveaway.id,
        before_data={"is_active": True},
        after_data={"is_active": False},
        source="dashboard",
    )

    db.commit()
    db.refresh(giveaway)

    return {
        "success": True,
        "message": "Giveaway ended without drawing a winner.",
        "giveaway_id": giveaway.id,
        "is_active": giveaway.is_active,
        "ended_at": giveaway.ended_at,
    }

@router.get("/{giveaway_id}/entries")
def get_giveaway_entries(
    giveaway_id: int,
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id,
        Giveaway.streamer_id == account.streamer_id,
    ).first()

    if giveaway is None:
        raise HTTPException(status_code=404, detail="Giveaway not found.")

    entries = db.query(GiveawayEntry).filter(
        GiveawayEntry.giveaway_id == giveaway_id,
        GiveawayEntry.streamer_id == account.streamer_id,
    ).order_by(GiveawayEntry.created_at.asc()).all()

    user_ids = [entry.user_id for entry in entries if entry.user_id is not None]
    users = (
        db.query(User).filter(
            User.streamer_id == account.streamer_id,
            User.id.in_(user_ids),
        ).all()
        if user_ids else []
    )
    users_by_id = {user.id: user for user in users}

    return {
        "giveaway_id": giveaway.id,
        "keyword": giveaway.keyword,
        "is_active": giveaway.is_active,
        "entries": [
            {
                "id": entry.id,
                "kick_username": entry.kick_username,
                "rainbet_username": (
                    users_by_id[entry.user_id].rainbet_username
                    if entry.user_id in users_by_id else None
                ),
                "user_id": entry.user_id,
                "entered_at": entry.created_at,
                "excluded": entry.user_id in giveaway_control(db, account.streamer_id, giveaway_id)["excluded_ids"],
            }
            for entry in entries
        ],
        "total": len(entries),
    }


@router.delete("/{giveaway_id}/entries/{entry_id}")
def remove_giveaway_entry(
    giveaway_id: int,
    entry_id: int,
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    giveaway_engine.lock_streamer(db, account.streamer_id)
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id,
        Giveaway.streamer_id == account.streamer_id,
        Giveaway.is_active.is_(True),
    ).first()
    if giveaway is None:
        raise HTTPException(status_code=404, detail="Active giveaway not found.")

    entry = db.query(GiveawayEntry).filter(
        GiveawayEntry.id == entry_id,
        GiveawayEntry.giveaway_id == giveaway_id,
        GiveawayEntry.streamer_id == account.streamer_id,
    ).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Giveaway entry not found.")

    record_audit_log(
        db,
        streamer_id=account.streamer_id,
        action="giveaway_entry_removed",
        actor_role=account.role,
        target_type="giveaway_entry",
        target_id=entry.id,
        before_data={"giveaway_id": giveaway_id, "kick_username": entry.kick_username, "user_id": entry.user_id},
        after_data={"removed": True},
        source="dashboard",
    )
    db.delete(entry)
    db.commit()
    return {"success": True, "message": "Participant removed."}


@router.delete("/{giveaway_id}/entries")
def clear_giveaway_entries(
    giveaway_id: int,
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    try:
        fresh, removed = clear_queue(db, account.streamer_id, giveaway_id)
        record_audit_log(db, streamer_id=account.streamer_id,
            action="giveaway_entries_cleared", actor_role=account.role,
            target_type="giveaway", target_id=giveaway_id,
            before_data={"entry_count": removed}, after_data={"entry_count": 0, "queue_id": fresh.id},
            source="dashboard")
        db.commit()
        return {"success": True, "removed": removed, "giveaway_id": fresh.id, "keyword": fresh.keyword}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, str(exc))


@router.delete("/{giveaway_id}")
def delete_completed_giveaway(
    giveaway_id: int,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    """Remove a completed giveaway from dashboard history without destroying payouts/draws."""
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id,
        Giveaway.streamer_id == account.streamer_id,
    ).first()
    if giveaway is None:
        raise HTTPException(status_code=404, detail="Giveaway not found.")
    if giveaway.is_active:
        raise HTTPException(status_code=409, detail="End the giveaway before removing it from history.")

    hidden = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == account.streamer_id,
        SystemSetting.category == "giveaway_history_hidden",
        SystemSetting.key == str(giveaway_id),
    ).first()
    if hidden is not None:
        return {"success": True, "message": "Already removed from dashboard history."}

    try:
        hidden = SystemSetting(
            streamer_id=account.streamer_id,
            category="giveaway_history_hidden",
            key=str(giveaway_id),
            value={"hidden": True},
            description="Hidden completed giveaway; retain historical winner and payout records.",
        )
        db.add(hidden)
        record_audit_log(
            db,
            streamer_id=account.streamer_id,
            action="giveaway_history_hidden",
            actor_role=account.role,
            target_type="giveaway",
            target_id=giveaway_id,
            before_data={"keyword": giveaway.keyword, "hidden": False},
            after_data={"hidden": True},
            source="dashboard",
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"success": True, "message": "Giveaway removed from dashboard history. Audit and payout records retained."}


@router.patch("/{giveaway_id}/pause")
def pause_giveaway(giveaway_id: int, data: GiveawayPauseRequest,
                   account: DashboardAccount = Depends(require_operational_roles),
                   db: Session = Depends(get_db)):
    giveaway_engine.lock_streamer(db, account.streamer_id)
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id, Giveaway.streamer_id == account.streamer_id,
        Giveaway.is_active.is_(True),
    ).first()
    if giveaway is None:
        raise HTTPException(404, "Active giveaway not found.")
    control = update_giveaway_control(db, account.streamer_id, giveaway_id, paused=data.paused)
    record_audit_log(db, streamer_id=account.streamer_id,
                     action="giveaway_paused" if data.paused else "giveaway_resumed",
                     actor_role=account.role, target_type="giveaway", target_id=giveaway_id,
                     after_data={"paused": data.paused}, source="dashboard")
    db.commit()
    return {"success": True, "control": control}


@router.post("/{giveaway_id}/entries/{entry_id}/exclude")
def exclude_giveaway_entry(giveaway_id: int, entry_id: int,
                           account: DashboardAccount = Depends(require_operational_roles),
                           db: Session = Depends(get_db)):
    giveaway_engine.lock_streamer(db, account.streamer_id)
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id, Giveaway.streamer_id == account.streamer_id,
        Giveaway.is_active.is_(True),
    ).first()
    if giveaway is None:
        raise HTTPException(404, "Active giveaway not found.")
    entry = db.query(GiveawayEntry).filter(
        GiveawayEntry.id == entry_id, GiveawayEntry.giveaway_id == giveaway_id,
        GiveawayEntry.streamer_id == account.streamer_id,
        GiveawayEntry.user_id.isnot(None),
    ).first()
    if entry is None:
        raise HTTPException(404, "Participant not found.")
    excluded = giveaway_control(db, account.streamer_id, giveaway_id)["excluded_ids"]
    control = update_giveaway_control(db, account.streamer_id, giveaway_id,
                                       excluded_ids=excluded + [entry.user_id])
    record_audit_log(db, streamer_id=account.streamer_id,
                     action="giveaway_participant_excluded", actor_role=account.role,
                     target_type="giveaway_entry", target_id=entry_id,
                     after_data={"user_id": entry.user_id}, source="dashboard")
    db.commit()
    return {"success": True, "control": control}


@router.delete("/{giveaway_id}/exclusions/{user_id}")
def restore_giveaway_participant(giveaway_id: int, user_id: int,
                                account: DashboardAccount = Depends(require_operational_roles),
                                db: Session = Depends(get_db)):
    giveaway_engine.lock_streamer(db, account.streamer_id)
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id, Giveaway.streamer_id == account.streamer_id,
        Giveaway.is_active.is_(True),
    ).first()
    if giveaway is None:
        raise HTTPException(404, "Active giveaway not found.")
    excluded = giveaway_control(db, account.streamer_id, giveaway_id)["excluded_ids"]
    if user_id not in excluded:
        raise HTTPException(404, "Exclusion not found.")
    control = update_giveaway_control(db, account.streamer_id, giveaway_id,
                                       excluded_ids=[x for x in excluded if x != user_id])
    record_audit_log(db, streamer_id=account.streamer_id,
                     action="giveaway_participant_restored", actor_role=account.role,
                     target_type="user", target_id=user_id,
                     after_data={"giveaway_id": giveaway_id}, source="dashboard")
    db.commit()
    return {"success": True, "control": control}


def execute_draw(db, streamer_id, giveaway_id, data, reroll=False):
    if giveaway_engine.lock_streamer(db, streamer_id) is None:
        raise ValueError("Streamer not found.")
    key = f"request:{data.request_id}" if data.request_id else None
    prior = giveaway_engine.setting(db, streamer_id, key) if key else None
    if prior:
        saved = prior.value
        if saved.get("giveaway_id") != giveaway_id or saved.get("reroll") != reroll:
            raise ValueError("Request ID already used for another draw.")
        return saved
    if data.expected_previous_draw_id is not None:
        latest=db.query(func.max(GiveawayDraw.id)).filter_by(streamer_id=streamer_id,giveaway_id=giveaway_id).scalar() or 0
        if latest != data.expected_previous_draw_id:
            db.rollback()
            raise HTTPException(409,"The draw state changed. Refresh the queue before drawing again.")
    result = draw_giveaway_winner(db, streamer_id, giveaway_id, winner_count=data.winner_count,
                                  reroll=reroll, commit=False)
    create_draw_claims(db, streamer_id, result["draw_id"], commit=False)
    if key:
        giveaway_engine.store(db, streamer_id, key, result)
    db.commit()
    return result


@router.post("/{giveaway_id}/draw")
def draw_winner(giveaway_id: int, data: GiveawayDrawRequest = GiveawayDrawRequest(),
                account: DashboardAccount = Depends(require_operational_roles),
                db: Session = Depends(get_db)):
    try:
        return {"success": True, "result": execute_draw(db, account.streamer_id, giveaway_id, data)}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{giveaway_id}/reroll")
def reroll_winner(giveaway_id: int, data: GiveawayDrawRequest = GiveawayDrawRequest(),
                  account: DashboardAccount = Depends(require_operational_roles),
                  db: Session = Depends(get_db)):
    try:
        return {"success": True, "result": execute_draw(db, account.streamer_id, giveaway_id, data, reroll=True)}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/prize-history")
def get_prize_history(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
                      account: DashboardAccount = Depends(require_operational_roles),
                      db: Session = Depends(get_db)):
    return list_prize_history(db, account.streamer_id, offset, limit)


@router.get("/draw-records/{draw_id}")
def inspect_draw_record(draw_id:int, account: DashboardAccount=Depends(require_operational_roles),
                        db:Session=Depends(get_db)):
    import hashlib, json
    draw=db.query(GiveawayDraw).filter_by(streamer_id=account.streamer_id,id=draw_id).first()
    if draw is None:
        raise HTTPException(404,"Draw not found.")
    snapshot=draw.entry_snapshot or []
    digest=hashlib.sha256(json.dumps(snapshot,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    winners=draw.winners or []
    membership_ok=(bool(winners) and len({w['user_id'] for w in winners})==len(winners) and all(w in snapshot for w in winners))
    transcript=None; replay_matches=None
    if draw.draw_method.startswith("hash_rank_v1_") and draw.notes:
        try:
            proof=json.loads(draw.notes)
            if proof.get('scheme')=="hash_rank_v1_replay":
                seed=bytes.fromhex(proof['seed_hex'])
                if len(seed)!=32: raise ValueError("Invalid seed")
                transcript=proof
                replay_matches=giveaway_engine.hash_rank(snapshot,len(winners),seed)==winners
        except (ValueError,TypeError,KeyError,AttributeError):
            replay_matches=False
    return {"draw_id":draw.id,"draw_method":draw.draw_method,"snapshot_hash":draw.snapshot_hash,
            "snapshot_matches":digest==draw.snapshot_hash,"winner_membership_matches":membership_ok,
            "entry_snapshot":snapshot,"winners":winners,"transcript":transcript,"hash_replay_matches":replay_matches,
            "independent_entropy_verified":False,
            "verification_scope":"Stored-record integrity and hash replay only; not proof of unbiased entropy."}


@router.get("/{giveaway_id}/draw")
def get_giveaway_draw(
    giveaway_id: int,
    account: DashboardAccount = Depends(require_operational_roles),
    db: Session = Depends(get_db),
):
    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id,
        Giveaway.streamer_id == account.streamer_id,
    ).first()

    if giveaway is None:
        raise HTTPException(status_code=404, detail="Giveaway not found.")

    draw = db.query(GiveawayDraw).filter(
        GiveawayDraw.giveaway_id == giveaway_id,
        GiveawayDraw.streamer_id == account.streamer_id,
    ).order_by(GiveawayDraw.id.desc()).first()

    if draw is None:
        raise HTTPException(status_code=404, detail="No draw has been completed.")

    return {
        "giveaway_id": giveaway.id,
        "draw_id": draw.id,
        "winners": draw.winners,
        "entry_count": draw.entry_count,
        "entry_snapshot": draw.entry_snapshot,
        "snapshot_hash": draw.snapshot_hash,
        "draw_method": draw.draw_method,
        "drawn_at": draw.drawn_at,
    }



class GiveawayPayoutRequest(BaseModel):
    draw_id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    unit: str = Field(min_length=1, max_length=12, pattern=r"^[a-zA-Z]{1,12}$")


@router.get("/winner-claims")
def get_winner_claims(account: DashboardAccount = Depends(require_operational_roles),
                      db: Session = Depends(get_db)):
    return {"success": True, "claims": list_claims(db, account.streamer_id)}


@router.post("/confirm-payout")
def confirm_giveaway_payout(data: GiveawayPayoutRequest,
                            account: DashboardAccount = Depends(require_owner_or_admin),
                            db: Session = Depends(get_db)):
    try:
        return {"success": True, "claim": save_payout(db, account.streamer_id,
            data.draw_id, data.user_id, data.amount, data.unit, account.role)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class GiveawayNotificationSettings(BaseModel):
    channel_id: str = Field(pattern=r"^[0-9]{15,25}$")
    message_template: str | None = Field(default=None,max_length=1200)


@router.get("/notification-channels")
async def get_discord_notification_channels(
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    """List writable text channels in this streamer's configured Discord guild."""
    import aiohttp
    from backend.app.core.config import get_settings

    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id).first()
    if not streamer or not streamer.discord_guild_id:
        raise HTTPException(409, "This streamer has no Discord server configured.")
    token = get_settings().get_discord_bot_token()
    if not token:
        raise HTTPException(503, "Platform Discord bot token is not configured.")
    url = f"https://discord.com/api/v10/guilds/{streamer.discord_guild_id}/channels"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as http:
            async with http.get(url, headers={"Authorization": f"Bot {token}"}) as result:
                if result.status == 403:
                    raise HTTPException(403, "Discord bot cannot view this server's channels. Verify the bot is in this Discord server.")
                if result.status == 404:
                    raise HTTPException(404, "Discord server not found for this bot. Check the configured guild ID.")
                if result.status != 200:
                    raise HTTPException(502, f"Discord channel lookup failed (HTTP {result.status}).")
                channels = await result.json()
    except (aiohttp.ClientError, TimeoutError) as exc:
        raise HTTPException(502, "Unable to reach Discord to retrieve channel list.") from exc
    # Only text or announcement channels; bot send permission still checked by Discord at delivery.
    choices = sorted([{"id": str(c["id"]), "name": str(c.get("name", "channel")),
                       "category_id": c.get("parent_id")}
                      for c in channels if c.get("type") in (0, 5)],
                     key=lambda c: c["name"].casefold())
    return {"guild_id": streamer.discord_guild_id, "channels": choices}


@router.post("/notification-test")
def queue_discord_giveaway_test(
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    """Queue one explicit delivery test using the same worker as giveaway payouts."""
    import secrets
    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id).first()
    config = db.query(DiscordNotification).filter(
        DiscordNotification.streamer_id == account.streamer_id,
        DiscordNotification.event_type == "giveaway_winner",
        DiscordNotification.enabled.is_(True)).first()
    if not streamer or not config or not streamer.discord_guild_id:
        raise HTTPException(409, "Configure a Discord giveaway notification channel first.")
    if streamer.discord_guild_id != config.guild_id:
        raise HTTPException(409, "Discord guild mismatch. Re-save the notification channel.")
    delivery = NotificationDelivery(streamer_id=account.streamer_id,
        notification_id=config.id, event_type="giveaway_payout",
        idempotency_key=f"giveaway-delivery-test:{secrets.token_hex(12)}",
        destination_guild_id=config.guild_id,
        destination_channel_id=config.channel_id,
        message_content="KCMS giveaway notification test. Your Discord delivery channel is connected.",
        status="pending", attempts=0, max_attempts=3,
        payload={"test": True})
    db.add(delivery)
    db.commit()
    db.refresh(delivery)
    return {"success": True, "delivery_id": delivery.id, "status": "pending"}


@router.get("/notification-settings")
def get_giveaway_notification_settings(
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db)):
    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id).first()
    config = db.query(DiscordNotification).filter(
        DiscordNotification.streamer_id == account.streamer_id,
        DiscordNotification.event_type == 'giveaway_winner').first()
    return {'guild_id': streamer.discord_guild_id if streamer else None,
            'channel_id': config.channel_id if config else '',
            'enabled': bool(config and config.enabled),
            'message_template': (config.options or {}).get('payout_template','') if config else ''}


@router.put("/notification-settings")
def set_giveaway_notification_settings(data: GiveawayNotificationSettings,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db)):
    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id).first()
    if streamer is None or not streamer.discord_guild_id:
        raise HTTPException(409, 'Connect a Discord server to this streamer first.')
    config = db.query(DiscordNotification).filter(
        DiscordNotification.streamer_id == account.streamer_id,
        DiscordNotification.event_type == 'giveaway_winner').with_for_update().first()
    if not config:
        config = DiscordNotification(streamer_id=account.streamer_id,
            event_type='giveaway_winner', guild_id=streamer.discord_guild_id,
            channel_id=data.channel_id,
            message_template='Giveaway winner: {kick_username}, prize {amount} {unit}',
            enabled=True)
        db.add(config)
    else:
        config.guild_id = streamer.discord_guild_id
        config.channel_id = data.channel_id
        config.enabled = True
    if data.message_template is not None:
        config.options = {**(config.options or {}), "payout_template": data.message_template.strip()}
    record_audit_log(db, streamer_id=account.streamer_id,
        action='giveaway_notification_channel_updated', actor_role=account.role,
        target_type='discord_notification', target_id=config.id,
        after_data={'channel_id': data.channel_id}, source='dashboard')
    db.commit()
    return {'success': True, 'guild_id': streamer.discord_guild_id, 'channel_id': data.channel_id}


@router.get("/notification-deliveries")
def get_notification_deliveries(
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    hidden = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == account.streamer_id,
        SystemSetting.category == "dashboard_view",
        SystemSetting.key == "discord_deliveries_hidden_through_id",
    ).first()
    hidden_id = int((hidden.value or {}).get("max_id", 0)) if hidden else 0
    rows = db.query(NotificationDelivery).filter(
        NotificationDelivery.streamer_id == account.streamer_id,
        NotificationDelivery.event_type == "giveaway_payout",
        NotificationDelivery.id > hidden_id,
    ).order_by(NotificationDelivery.id.desc()).limit(30).all()
    return {"deliveries": [{
        "id": row.id, "status": row.status, "attempts": row.attempts,
        "last_error": row.last_error, "channel_id": row.destination_channel_id,
        "content": row.message_content, "created_at": row.created_at,
        "delivered_at": row.delivered_at,
    } for row in rows]}




@router.post("/notification-deliveries/clear")
def clear_visible_notification_deliveries(
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    """Hide old dashboard delivery rows, not underlying worker queue or payout evidence."""
    highest_id = db.query(func.max(NotificationDelivery.id)).filter(
        NotificationDelivery.streamer_id == account.streamer_id,
        NotificationDelivery.event_type == "giveaway_payout",
    ).scalar() or 0
    setting = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == account.streamer_id,
        SystemSetting.category == "dashboard_view",
        SystemSetting.key == "discord_deliveries_hidden_through_id",
    ).first()
    if setting is None:
        setting = SystemSetting(
            streamer_id=account.streamer_id, category="dashboard_view",
            key="discord_deliveries_hidden_through_id",
            description="Discord giveaway delivery status display cutoff",
        )
        db.add(setting)
    old_id = int((setting.value or {}).get("max_id", 0))
    setting.value = {"max_id": max(old_id, int(highest_id))}
    db.commit()
    return {"success": True, "message": "Existing delivery status hidden; queued messages and records preserved."}

@router.post("/notification-deliveries/{delivery_id}/retry")
def retry_failed_notification(
    delivery_id: int,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    delivery = db.query(NotificationDelivery).filter(
        NotificationDelivery.id == delivery_id,
        NotificationDelivery.streamer_id == account.streamer_id,
        NotificationDelivery.event_type == "giveaway_payout",
    ).with_for_update().first()
    if delivery is None:
        raise HTTPException(404, "Notification not found.")
    if delivery.status != "failed":
        raise HTTPException(409, "Only failed notifications can be retried; sent or pending deliveries must not be duplicated.")
    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id).first()
    if streamer is None or streamer.discord_guild_id != delivery.destination_guild_id:
        raise HTTPException(409, "Configured streamer Discord guild does not match the notification destination.")
    delivery.status = "pending"
    delivery.attempts = 0
    delivery.next_retry_at = None
    delivery.last_error = None
    record_audit_log(db, streamer_id=account.streamer_id,
        action="giveaway_notification_retried", actor_role=account.role,
        target_type="notification_delivery", target_id=delivery.id, source="dashboard")
    db.commit()
    return {"success": True, "status": "pending"}


class GiveawayOverrideRequest(BaseModel):
    draw_id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=300)


@router.post("/override-expired-claim")
def override_expired_giveaway_claim(data: GiveawayOverrideRequest,
                                   account: DashboardAccount = Depends(require_owner_or_admin),
                                   db: Session = Depends(get_db)):
    try:
        return {'success': True, 'claim': override_expired_claim(db, account.streamer_id,
            data.draw_id, data.user_id, account.role, data.reason)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class GiveawayDismissRequest(BaseModel):
    draw_id: int = Field(gt=0)
    user_id: int = Field(gt=0)


@router.post("/dismiss-expired-claim")
def dismiss_expired_giveaway_claim(data: GiveawayDismissRequest,
                                  account: DashboardAccount = Depends(require_owner_or_admin),
                                  db: Session = Depends(get_db)):
    try:
        return {'success': True, 'claim': dismiss_expired_claim(db, account.streamer_id,
            data.draw_id, data.user_id, account.role)}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
