from backend.app.services.audit_service import record_audit_log
"""Bonus hunt studio: tenant-scoped operations and token-gated OBS data.

Decimal stakes/payouts are stored as strings inside JSON; legacy integer columns are compatibility summaries only.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import secrets
from decimal import Decimal, ROUND_DOWN
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, exists
from backend.app.models.hunt_prediction import HuntPrediction
from backend.app.api.auth_dependencies import require_roles, require_owner_or_admin

# Operational Moderators can run live sessions, not configure or erase them.
require_operational_roles = require_roles("owner", "admin", "moderator")
from backend.app.database.dependencies import get_db
from backend.app.models.bonus_hunt import BonusHunt
from backend.app.models.dashboard_account import DashboardAccount

router = APIRouter(prefix="/bonus-hunts", tags=["Bonus Hunts"])
viewer = require_roles("owner", "admin", "moderator")
MAX = 100000000000
CENT = Decimal("0.01")

def amount(value):
    """Read legacy numbers and new JSON decimal strings without binary float arithmetic."""
    return Decimal(str(value or 0))

def stored(value):
    return str(amount(value).quantize(CENT))

def num(value):
    return float(amount(value))

def legacy_integer(value):
    # Integer columns remain populated for compatibility, but are not used as financial truth.
    return min(2147483647, int(amount(value).to_integral_value(rounding=ROUND_DOWN)))

class NewHunt(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    starting_balance: Decimal = Field(default=Decimal("0"), ge=0, le=MAX, decimal_places=2)
    currency: str = Field(default="", max_length=12)
    goal_multiplier: int = Field(default=100, ge=1, le=100000)

class HuntStatus(BaseModel):
    status: Literal["active", "paused", "completed", "planned"]

class NewBonus(BaseModel):
    slot: str = Field(min_length=1, max_length=150)
    bet: Decimal = Field(gt=0, le=MAX, decimal_places=2)
    provider: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=500)

class UpdateBonus(BaseModel):
    slot: str = Field(min_length=1, max_length=150)
    bet: Decimal = Field(gt=0, le=MAX, decimal_places=2)
    provider: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=500)

class OpenBonus(BaseModel):
    payout: Decimal = Field(ge=0, le=MAX, decimal_places=2)

class HuntOptions(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    starting_balance: Decimal = Field(ge=0, le=MAX, decimal_places=2)
    currency: str = Field(default="", max_length=12)
    goal_multiplier: int = Field(default=100, ge=1, le=100000)
    notes: str = Field(default="", max_length=1500)
    is_public: bool = True

class MoveBonus(BaseModel):
    direction: Literal["up", "down"]

class ArchiveHunt(BaseModel):
    archived: bool

def fetch(db, streamer_id, hunt_id):
    hunt = db.query(BonusHunt).filter_by(id=hunt_id, streamer_id=streamer_id).first()
    if not hunt:
        raise HTTPException(404, "Bonus hunt not found")
    return hunt

def ensure_editable(h):
    if h.status == "completed":
        raise HTTPException(409, "Completed hunts are read-only")

def store(h, settings):
    """Preserve JSON edits and avoid treating per-spin bet as acquisition cost."""
    entries = settings.get("entries", [])
    settings = deepcopy(settings)
    h.settings = settings
    h.total_bonuses = len(entries)
    h.opened_bonuses = sum(e.get("payout") is not None for e in entries)
    # Legacy INTEGER columns cannot represent cents. The actual values are in JSON.
    h.total_wager = legacy_integer(sum((amount(e.get("bet")) for e in entries), Decimal("0")))
    total_payout = sum((amount(e.get("payout")) for e in entries), Decimal("0"))
    h.total_win = legacy_integer(total_payout)
    start = amount(settings.get("starting_balance_decimal", h.starting_balance))
    h.current_balance = legacy_integer(start + total_payout)


def details(h, public=False):
    settings = h.settings or {}
    raw_entries = deepcopy(settings.get("entries", []))
    finished = [e for e in raw_entries if e.get("payout") is not None]
    pending = [e for e in raw_entries if e.get("payout") is None]
    total_bet = sum((amount(e.get("bet")) for e in raw_entries), Decimal("0"))
    total_payout = sum((amount(e.get("payout")) for e in finished), Decimal("0"))
    starting_balance = amount(settings.get("starting_balance_decimal", h.starting_balance))
    best_win = max(finished, key=lambda e: amount(e["payout"])) if finished else None
    best_x = max(finished, key=lambda e: amount(e["payout"]) / amount(e["bet"])) if finished else None
    average_x = (sum((amount(e["payout"]) / amount(e["bet"]) for e in finished), Decimal("0")) / len(finished)) if finished else None
    pending_bets = sum((amount(e.get("bet")) for e in pending), Decimal("0"))
    remaining = max(Decimal("0"), starting_balance - total_payout)

    def decorate(e):
        if e is None: return None
        return {**e, "bet": num(e["bet"]),
                "payout": num(e["payout"]) if e.get("payout") is not None else None,
                "multiplier": round(num(amount(e["payout"]) / amount(e["bet"])), 4) if e.get("payout") is not None else None}

    result = {
        "id": h.id, "title": h.title, "status": h.status,
        "starting_balance": num(starting_balance),
        # Current balance only estimates starting balance plus winnings; no bet subtraction.
        "current_balance": num(starting_balance + total_payout),
        "total_cost": None, "total_bet": num(total_bet), "total_payout": num(total_payout),
        "profit": None, "roi_percent": None,
        "total_bonuses": len(raw_entries), "opened_bonuses": len(finished),
        "break_even_remaining": num(remaining),
        # X required for *unopened* bonuses to return the chosen starting bankroll target.
        "break_even_multiplier": round(num(remaining / pending_bets), 4) if pending_bets else None,
        "average_multiplier": round(num(average_x), 4) if average_x is not None else None,
        "goal_reached": best_x is not None and (amount(best_x["payout"]) >= amount(best_x["bet"]) * amount(settings.get("goal_multiplier", 100))),
        "best_win": decorate(best_win), "best_multiplier": decorate(best_x),
        "entries": [decorate(e) for e in raw_entries], "currency": settings.get("currency", ""),
        "goal_multiplier": settings.get("goal_multiplier", 100),
        "notes": h.notes or "", "is_public": h.is_public,
        "archived": bool(settings.get("archived", False)), "history_hidden": bool(settings.get("history_hidden", False)), "created_at": h.created_at,
        "started_at": h.started_at, "completed_at": h.completed_at,
    }
    if not public: result["overlay_token"] = settings.get("overlay_token")
    return result

@router.get("")
def list_hunts(account: DashboardAccount = Depends(viewer), db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc)-timedelta(days=30)
    # A completed hunt is still operational while any prediction is unsettled or its results are unannounced.
    unresolved = exists().where(and_(HuntPrediction.hunt_id==BonusHunt.id,
        HuntPrediction.streamer_id==BonusHunt.streamer_id,
        or_(HuntPrediction.status!='settled',HuntPrediction.settled_at.is_(None),
            HuntPrediction.settled_at>=since,HuntPrediction.results_announced_at.is_(None),HuntPrediction.results_announced_at>=since)))
    q = db.query(BonusHunt).filter_by(streamer_id=account.streamer_id).filter(or_(BonusHunt.status!='completed',BonusHunt.completed_at.is_(None),BonusHunt.completed_at>=since,unresolved))
    return {"hunts": [details(h) for h in q.order_by(BonusHunt.id.desc()).limit(100).all()]}

@router.post("")
def create(data: NewHunt, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    if not data.title.strip(): raise HTTPException(422, "Hunt title cannot be blank")
    h = BonusHunt(streamer_id=account.streamer_id, title=data.title.strip(), starting_balance=legacy_integer(data.starting_balance),
                  current_balance=legacy_integer(data.starting_balance), status="planned",
                  settings={"entries": [], "starting_balance_decimal": stored(data.starting_balance), "currency": data.currency.strip(), "goal_multiplier": data.goal_multiplier,
                            "overlay_token": secrets.token_urlsafe(24)})
    db.add(h); db.commit(); db.refresh(h); return details(h)

@router.get("/overlay/{token}")
def overlay(token: str, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    from backend.app.models.streamer import Streamer
    for h in db.query(BonusHunt).join(Streamer, Streamer.id == BonusHunt.streamer_id).filter(Streamer.is_active.is_(True), BonusHunt.is_public.is_(True)).order_by(BonusHunt.id.desc()).limit(1000):
        if secrets.compare_digest((h.settings or {}).get("overlay_token", ""), token): return details(h, public=True)
    raise HTTPException(404, "Overlay not found")

@router.get("/{hunt_id}")
def get_hunt(hunt_id: int, account: DashboardAccount = Depends(viewer), db: Session = Depends(get_db)):
    return details(fetch(db, account.streamer_id, hunt_id))

@router.patch("/{hunt_id}/options")
def update_options(hunt_id: int, data: HuntOptions, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id); ensure_editable(h)
    if not data.title.strip(): raise HTTPException(422, "Hunt title cannot be blank")
    settings = deepcopy(h.settings or {})
    settings.update(currency=data.currency.strip(), goal_multiplier=data.goal_multiplier, starting_balance_decimal=stored(data.starting_balance))
    h.title = data.title.strip(); h.starting_balance = legacy_integer(data.starting_balance); h.notes = data.notes.strip(); h.is_public = data.is_public
    store(h, settings); db.commit(); return details(h)

@router.patch("/{hunt_id}/archive")
def archive(hunt_id: int, data: ArchiveHunt, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id)
    if h.status != "completed": raise HTTPException(409, "Only completed hunts can be archived")
    settings = deepcopy(h.settings or {}); settings["archived"] = data.archived
    store(h, settings); db.commit(); return details(h)

@router.post("/{hunt_id}/bonuses")
def add_bonus(hunt_id: int, data: NewBonus, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id); ensure_editable(h)
    if h.status != "planned": raise HTTPException(409, "New slots can only be added before the hunt starts")
    if not data.slot.strip(): raise HTTPException(422, "Slot name cannot be blank")
    settings = deepcopy(h.settings or {}); settings.setdefault("entries", []).append({
        "id": secrets.token_hex(8), "slot": data.slot.strip(), "bet": stored(data.bet),
        "provider": data.provider.strip(), "notes": data.notes.strip(), "payout": None})
    store(h, settings); db.commit(); return details(h)

@router.patch("/{hunt_id}/bonuses/{entry_id}")
def update_bonus(hunt_id: int, entry_id: str, data: UpdateBonus, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id); ensure_editable(h)
    if not data.slot.strip(): raise HTTPException(422, "Slot name cannot be blank")
    settings = deepcopy(h.settings or {})
    entry = next((e for e in settings.get("entries", []) if e["id"] == entry_id), None)
    if entry is None: raise HTTPException(404, "Bonus not found")
    if entry.get("payout") is not None and data.bet != amount(entry.get("bet")):
        raise HTTPException(409, "Reset this bonus payout before changing its bet")
    entry.update(slot=data.slot.strip(), bet=stored(data.bet), provider=data.provider.strip(), notes=data.notes.strip())
    entry.pop("cost", None)
    store(h, settings); db.commit(); return details(h)

@router.post("/{hunt_id}/bonuses/{entry_id}/open")
def open_bonus(hunt_id: int, entry_id: str, data: OpenBonus, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id); ensure_editable(h)
    settings = deepcopy(h.settings or {})
    entry = next((e for e in settings.get("entries", []) if e["id"] == entry_id), None)
    if entry is None: raise HTTPException(404, "Bonus not found")
    if h.status == "paused": raise HTTPException(409, "Resume hunt before recording payouts")
    entry["payout"] = stored(data.payout)
    store(h, settings); db.commit(); return details(h)

@router.post("/{hunt_id}/bonuses/{entry_id}/reset")
def reset_bonus(hunt_id: int, entry_id: str, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id); ensure_editable(h)
    settings = deepcopy(h.settings or {})
    entry = next((e for e in settings.get("entries", []) if e["id"] == entry_id), None)
    if entry is None: raise HTTPException(404, "Bonus not found")
    entry["payout"] = None
    store(h, settings); db.commit(); return details(h)

@router.post("/{hunt_id}/bonuses/{entry_id}/move")
def move_bonus(hunt_id: int, entry_id: str, data: MoveBonus, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id); ensure_editable(h)
    settings = deepcopy(h.settings or {}); entries = settings.get("entries", [])
    idx = next((i for i, e in enumerate(entries) if e["id"] == entry_id), None)
    if idx is None: raise HTTPException(404, "Bonus not found")
    other = idx + (-1 if data.direction == "up" else 1)
    if 0 <= other < len(entries): entries[idx], entries[other] = entries[other], entries[idx]
    store(h, settings); db.commit(); return details(h)

@router.delete("/{hunt_id}/bonuses/{entry_id}")
def remove_bonus(hunt_id: int, entry_id: str, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id); ensure_editable(h)
    if h.status != "planned": raise HTTPException(409, "Slots cannot be removed after opening starts")
    settings = deepcopy(h.settings or {}); entries = settings.get("entries", [])
    filtered = [e for e in entries if e["id"] != entry_id]
    if len(filtered) == len(entries): raise HTTPException(404, "Bonus not found")
    settings["entries"] = filtered
    store(h, settings); db.commit(); return details(h)


class HistoryVisibility(BaseModel):
    hidden: bool

@router.patch("/{hunt_id}/history")
def history_visibility(hunt_id: int, data: HistoryVisibility, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id)
    if h.status != "completed": raise HTTPException(409, "Finish or close the hunt before removing it from history")
    settings = deepcopy(h.settings or {})
    settings["history_hidden"] = data.hidden
    store(h, settings)
    db.commit()
    return details(h)

@router.post("/history/clear")
def clear_finished_history(account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    hunts = db.query(BonusHunt).filter_by(streamer_id=account.streamer_id, status="completed").all()
    changed = 0
    for h in hunts:
        settings = deepcopy(h.settings or {})
        if not settings.get("history_hidden"):
            settings["history_hidden"] = True
            store(h, settings)
            changed += 1
    db.commit()
    return {"hidden": changed, "message": "Completed hunts hidden from history; underlying results preserved"}

@router.post("/{hunt_id}/duplicate")
def duplicate_hunt(hunt_id: int, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    original = fetch(db, account.streamer_id, hunt_id)
    settings = deepcopy(original.settings or {})
    settings["overlay_token"] = secrets.token_urlsafe(24)
    settings.pop("archived", None)
    settings.pop("history_hidden", None)
    settings["entries"] = [{**e, "id": secrets.token_hex(8), "payout": None} for e in settings.get("entries", [])]
    clone = BonusHunt(streamer_id=account.streamer_id, title=(original.title[:140] + " Copy"),
                      status="planned", starting_balance=original.starting_balance,
                      current_balance=original.starting_balance, notes=original.notes, is_public=original.is_public)
    store(clone, settings)
    db.add(clone); db.commit(); db.refresh(clone)
    return details(clone)

@router.patch("/{hunt_id}/status")
def set_status(hunt_id: int, data: HuntStatus, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    # Lock the hunt so publication cannot race its status transitions.
    h = db.query(BonusHunt).filter_by(streamer_id=account.streamer_id, id=hunt_id).with_for_update().first()
    if not h: raise HTTPException(404, "Hunt not found")
    transitions = {"planned": {"active", "completed"}, "active": {"paused", "completed"},
                   "paused": {"active", "completed"}, "completed": {"active", "planned"}}
    if data.status not in transitions.get(h.status, set()):
        raise HTTPException(409, f"Cannot change hunt from {h.status} to {data.status}")
    if h.status == "completed" and data.status == "planned" and h.started_at is not None:
        raise HTTPException(409, "A started hunt can only be reopened for opening; new slots remain locked")
    previous = h.status
    # Starting a planned hunt atomically closes its Discord guesses.
    if previous == "planned" and data.status == "active":
        from backend.app.models.hunt_prediction import HuntPrediction
        prediction = db.query(HuntPrediction).filter_by(streamer_id=account.streamer_id, hunt_id=hunt_id).with_for_update().first()
        if prediction and prediction.status in ("open", "publishing"):
            prediction.status = "closed"
            prediction.closed_at = datetime.now(timezone.utc)
            record_audit_log(db, streamer_id=account.streamer_id,
                action="hunt_predictions_auto_closed", actor_role=account.role,
                target_type="hunt_prediction", target_id=prediction.id, source="dashboard")
    h.status = data.status
    if previous == "completed" and data.status != "completed":
        h.completed_at = None
        settings = deepcopy(h.settings or {}); settings["archived"] = False; settings["history_hidden"] = False; h.settings = settings
    if data.status == "active" and not h.started_at: h.started_at = datetime.now(timezone.utc)
    if data.status == "completed":
        h.completed_at = datetime.now(timezone.utc)
        from backend.app.api.hunt_predictions import auto_settle_completed_hunt
        auto_settle_completed_hunt(db, h, account)
    db.commit(); return details(h)
