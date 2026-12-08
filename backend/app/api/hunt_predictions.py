"""Streamer-authenticated lifecycle management of Discord bonus-hunt guesses."""
import re
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from backend.app.api.auth_dependencies import require_roles, require_owner
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.streamer import Streamer
from backend.app.models.system_setting import SystemSetting
from backend.app.models.user import User
from backend.app.models.bonus_hunt import BonusHunt
from backend.app.models.hunt_prediction import HuntPrediction, HuntPredictionGuess
from backend.app.services.audit_service import record_audit_log

router = APIRouter(prefix="/bonus-hunts", tags=["Hunt Predictions"])
operator = require_roles("owner", "moderator", "admin")

class ChannelRequest(BaseModel):
    channel_id: str = Field(min_length=17, max_length=20)
    message_template: str | None = Field(default=None,max_length=1200)

class GuessEditRequest(BaseModel):
    value: Decimal = Field(ge=0, le=100000000000, decimal_places=2)


def prediction_for(db, streamer_id, hunt_id, *, lock=False, lock_hunt=False):
    hunt_query = db.query(BonusHunt).filter_by(streamer_id=streamer_id, id=hunt_id)
    hunt = hunt_query.with_for_update().first() if lock_hunt else hunt_query.first()
    if not hunt:
        raise HTTPException(404, "Hunt not found")
    q = db.query(HuntPrediction).filter_by(hunt_id=hunt_id, streamer_id=streamer_id)
    return hunt, (q.with_for_update().first() if lock else q.first())


def highest_multiplier(hunt):
    values = []
    for entry in (hunt.settings or {}).get("entries", []):
        if entry.get("payout") is None:
            continue
        bet = Decimal(str(entry.get("bet", "0")))
        if bet > 0:
            values.append(Decimal(str(entry["payout"])) / bet)
    return max(values) if values else None


def calculated_balance(hunt):
    """Prediction target: total recorded payouts only, excluding starting balance."""
    entries = (hunt.settings or {}).get("entries", [])
    return sum((Decimal(str(e["payout"])) for e in entries if e.get("payout") is not None), Decimal("0")).quantize(Decimal("0.01"))


def winners(rows, category, target):
    candidates = [r for r in rows if r.category == category]
    if not candidates:
        return []
    difference = min(abs(Decimal(str(r.value)) - target) for r in candidates)
    return [{"discord_user_id": r.discord_user_id, "guess": str(r.value), "difference": str(difference)}
            for r in candidates if abs(Decimal(str(r.value)) - target) == difference]


def serialize(event, rows, hunt):
    if event is None:
        return {"event": None, "guesses": [], "winners": None}
    result = {"id": event.id, "hunt_id": event.hunt_id, "status": event.status,
        "channel_id": event.channel_id, "message_id": event.message_id,
        "last_error": event.last_error, "published_at": event.published_at,
        "closed_at": event.closed_at, "settled_at": event.settled_at,
        "final_balance": str(event.final_balance) if event.final_balance is not None else None,
        "final_highest_x": str(event.final_highest_x) if event.final_highest_x is not None else None}
    guesses = [{"discord_user_id": r.discord_user_id, "category": r.category,
                "value": str(r.value), "discord_username": None} for r in rows]
    outcome = None
    if event.status == "settled":
        outcome = {"balance": winners(rows, "balance", Decimal(event.final_balance)),
                   "highest_x": winners(rows, "highest_x", Decimal(event.final_highest_x))}
    return {"event": result, "guesses": guesses, "winners": outcome}


@router.get("/{hunt_id}/predictions")
def get_predictions(hunt_id: int, account: DashboardAccount = Depends(operator), db: Session = Depends(get_db)):
    hunt, event = prediction_for(db, account.streamer_id, hunt_id)
    rows = db.query(HuntPredictionGuess).filter_by(prediction_id=event.id, streamer_id=account.streamer_id).order_by(HuntPredictionGuess.updated_at).all() if event else []
    result = serialize(event, rows, hunt)
    ids = [r.discord_user_id for r in rows]
    people = db.query(User).filter(User.streamer_id == account.streamer_id,
        User.discord_id.in_(ids) | User.archived_discord_id.in_(ids)).all() if ids else []
    active = {str(u.discord_id): u for u in people if u.status != "deleted"}
    archives = {}
    for person in people:
        if person.archived_discord_id and person.archived_at:
            archives.setdefault(str(person.archived_discord_id), []).append(person)

    def aware(value):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    members = {}
    for row in rows:
        identity = str(row.discord_user_id)
        old = [u for u in archives.get(identity, []) if aware(u.archived_at) >= aware(row.updated_at)
               and (u.created_at is None or aware(u.created_at) <= aware(row.updated_at))]
        members[(identity, row.category)] = min(old, key=lambda u: aware(u.archived_at)) if old else active.get(identity)
    for guess in result["guesses"]:
        member = members.get((str(guess["discord_user_id"]), guess["category"]))
        guess["display_name"] = (member.kick_username or "Registered member") if member else "Registered member"
    # Private member information is returned only for winners, by this authorized, tenant-scoped dashboard endpoint.
    if result["winners"] is not None:
        for category in ("balance", "highest_x"):
            for winner in result["winners"][category]:
                member = members.get((str(winner["discord_user_id"]), category))
                winner["display_name"] = (member.kick_username or "Registered member") if member else "Registered member"
                winner["rainbet_username"] = member.rainbet_username if member else None
    return result


@router.get("/prediction-settings")
def get_prediction_settings(account: DashboardAccount = Depends(operator), db: Session = Depends(get_db)):
    item = db.query(SystemSetting).filter_by(streamer_id=account.streamer_id, category="hunt_predictions", key="discord_channel_id").first()
    template = db.query(SystemSetting).filter_by(streamer_id=account.streamer_id, category="hunt_predictions", key="winner_template").first()
    return {"channel_id": str(item.value or "") if item else "", "message_template": str(template.value or "") if template else ""}


@router.put("/prediction-settings")
def save_prediction_settings(data: ChannelRequest, account: DashboardAccount = Depends(require_owner), db: Session = Depends(get_db)):
    if data.message_template and data.message_template.strip() and not all(token in data.message_template for token in ("{balance_winners}", "{highest_x_winners}")):
        raise HTTPException(422, "Include both {balance_winners} and {highest_x_winners}, or leave the template blank for the default.")
    if not re.fullmatch(r"\d{17,20}", data.channel_id):
        raise HTTPException(422, "Invalid Discord channel ID")
    streamer = db.query(Streamer).filter_by(id=account.streamer_id).first()
    if not streamer or not streamer.discord_guild_id:
        raise HTTPException(409, "Connect Discord in Settings first")
    item = db.query(SystemSetting).filter_by(streamer_id=account.streamer_id, category="hunt_predictions", key="discord_channel_id").first()
    before = str(item.value or "") if item else ""
    if item: item.value = data.channel_id
    else: db.add(SystemSetting(streamer_id=account.streamer_id, category="hunt_predictions", key="discord_channel_id", value=data.channel_id))
    if data.message_template is not None:
        template = db.query(SystemSetting).filter_by(streamer_id=account.streamer_id, category="hunt_predictions", key="winner_template").first()
        if template: template.value = data.message_template.strip()
        else: db.add(SystemSetting(streamer_id=account.streamer_id, category="hunt_predictions", key="winner_template", value=data.message_template.strip()))
    record_audit_log(db, streamer_id=account.streamer_id, action="hunt_prediction_channel_changed", actor_role=account.role, target_type="hunt_prediction_settings", before_data={"channel_id": before}, after_data={"channel_id":data.channel_id}, source="dashboard")
    db.commit()
    return {"success":True, "channel_id":data.channel_id}


@router.patch("/{hunt_id}/predictions/guesses/{discord_user_id}/{category}")
def edit_guess(hunt_id: int, discord_user_id: str, category: str, data: GuessEditRequest,
               account: DashboardAccount = Depends(operator), db: Session = Depends(get_db)):
    if category not in ("balance", "highest_x") or not re.fullmatch(r"\d{15,22}", discord_user_id):
        raise HTTPException(422, "Invalid guess category or Discord ID")
    _, event = prediction_for(db, account.streamer_id, hunt_id, lock=True)
    if not event or event.status not in ("open", "closed"):
        raise HTTPException(409, "Guesses can only be corrected before settlement")
    if data.value.as_tuple().exponent < -2:
        raise HTTPException(422, "Predictions support at most 2 decimal places")
    row = db.query(HuntPredictionGuess).filter_by(prediction_id=event.id, streamer_id=account.streamer_id,
         discord_user_id=discord_user_id, category=category).first()
    if not row: raise HTTPException(404, "Guess not found")
    before = str(row.value)
    row.value = data.value
    row.updated_at = datetime.now(timezone.utc)
    record_audit_log(db, streamer_id=account.streamer_id, action="hunt_prediction_guess_corrected", actor_role=account.role,
         target_type="hunt_prediction_guess", target_id=row.id, before_data={"value":before}, after_data={"value":str(data.value)}, source="dashboard")
    db.commit()
    return {"success":True, "value":str(row.value)}


@router.post("/{hunt_id}/predictions")
def publish(hunt_id: int, account: DashboardAccount = Depends(operator), db: Session = Depends(get_db)):
    # Serialize publication with hunt status transitions (including completion).
    hunt, event = prediction_for(db, account.streamer_id, hunt_id, lock_hunt=True)
    streamer = db.query(Streamer).filter_by(id=account.streamer_id).first()
    if not streamer or not streamer.discord_guild_id:
        raise HTTPException(409, "Connect your Discord server first")
    if hunt.status != "planned":
        raise HTTPException(409, "Predictions can only be published before the hunt starts")
    setting = db.query(SystemSetting).filter_by(streamer_id=account.streamer_id, category="hunt_predictions", key="discord_channel_id").first()
    channel_id = str(setting.value or "") if setting else ""
    if not re.fullmatch(r"\d{17,20}", channel_id):
        raise HTTPException(409, "Configure a Discord prediction channel in Settings first")
    if event:
        raise HTTPException(409, "This hunt already has a prediction event")
    existing_open = db.query(HuntPrediction).filter(HuntPrediction.streamer_id == account.streamer_id,
        HuntPrediction.channel_id == channel_id, HuntPrediction.status.in_(("publishing", "open"))).first()
    if existing_open:
        raise HTTPException(409, "Close existing predictions in this Discord channel first")
    # Polling Discord bot publishes the buttons. Do not send bot credentials from the API.
    event = HuntPrediction(streamer_id=account.streamer_id, hunt_id=hunt_id,
                           guild_id=str(streamer.discord_guild_id), channel_id=channel_id,
                           status="publishing")
    db.add(event)
    record_audit_log(db, streamer_id=account.streamer_id,
        action="hunt_predictions_created", actor_role=account.role,
        target_type="hunt_prediction", target_id=hunt_id, source="dashboard")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Predictions already exist for this hunt")
    return {"success": True, "event_id": event.id, "status": "publishing"}


@router.post("/{hunt_id}/predictions/close")
def close(hunt_id: int, account: DashboardAccount = Depends(operator), db: Session = Depends(get_db)):
    _, event = prediction_for(db, account.streamer_id, hunt_id, lock=True)
    if not event or event.status not in ("open", "publishing"):
        raise HTTPException(409, "No open prediction event")
    event.status = "closed"
    event.closed_at = datetime.now(timezone.utc)
    record_audit_log(db, streamer_id=account.streamer_id,
        action="hunt_predictions_closed", actor_role=account.role,
        target_type="hunt_prediction", target_id=event.id, source="dashboard")
    db.commit()
    return {"success": True, "status": "closed"}


def settle_prediction_event(db, hunt, event, account):
    """Settle a locked event in the caller's transaction; no independent commit."""
    if not event or event.status != "closed":
        raise HTTPException(409, "Close predictions before settling")
    if hunt.status != "completed":
        raise HTTPException(409, "Finish the hunt before calculating winners")
    entries = (hunt.settings or {}).get("entries", [])
    if not entries or any(e.get("payout") is None for e in entries):
        raise HTTPException(409, "Open every bonus before calculating winners")
    highest = highest_multiplier(hunt)
    if highest is None:
        raise HTTPException(409, "Open at least one bonus before settling Highest X")
    event.final_balance = calculated_balance(hunt)
    event.final_highest_x = highest.quantize(Decimal("0.01"))
    event.settled_at = datetime.now(timezone.utc)
    event.status = "settled"
    record_audit_log(db, streamer_id=account.streamer_id,
        action="hunt_predictions_settled", actor_role=account.role,
        target_type="hunt_prediction", target_id=event.id, source="dashboard")


def auto_settle_completed_hunt(db, hunt, account):
    """Close and settle new completed hunts without altering existing completion rules.

    Incomplete/empty hunts still may be closed as before, but cannot produce a valid result.
    Previously settled events are immutable; no historical results are recalculated.
    """
    event = db.query(HuntPrediction).filter_by(streamer_id=account.streamer_id, hunt_id=hunt.id).with_for_update().first()
    if not event or event.status == "settled":
        return False
    if event.status in ("open", "publishing"):
        event.status = "closed"
        event.closed_at = datetime.now(timezone.utc)
        record_audit_log(db, streamer_id=account.streamer_id, action="hunt_predictions_auto_closed",
            actor_role=account.role, target_type="hunt_prediction", target_id=event.id, source="dashboard")
    entries = (hunt.settings or {}).get("entries", [])
    if event.status != "closed" or not entries or any(e.get("payout") is None for e in entries) or highest_multiplier(hunt) is None:
        return False
    settle_prediction_event(db, hunt, event, account)
    return True


@router.post("/{hunt_id}/predictions/settle")
def settle(hunt_id: int, account: DashboardAccount = Depends(operator), db: Session = Depends(get_db)):
    # Retain existing API compatibility for historical closed prediction events.
    hunt, event = prediction_for(db, account.streamer_id, hunt_id, lock=True, lock_hunt=True)
    settle_prediction_event(db, hunt, event, account)
    db.commit()
    rows = db.query(HuntPredictionGuess).filter_by(prediction_id=event.id, streamer_id=account.streamer_id).all()
    return serialize(event, rows, hunt)
