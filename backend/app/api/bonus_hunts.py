"""Tenant-scoped bonus hunts, with public token-gated read-only OBS views."""
from datetime import datetime, timezone
import secrets
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.app.api.auth_dependencies import require_roles, require_owner_or_admin
from backend.app.database.dependencies import get_db
from backend.app.models.bonus_hunt import BonusHunt
from backend.app.models.dashboard_account import DashboardAccount

router = APIRouter(prefix="/bonus-hunts", tags=["Bonus Hunts"])
viewer = require_roles("owner", "admin", "moderator")

class NewHunt(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    starting_balance: int = Field(default=0, ge=0, le=100000000000)

class HuntStatus(BaseModel):
    status: str

class NewBonus(BaseModel):
    slot: str = Field(min_length=1, max_length=150)
    cost: int = Field(ge=0, le=100000000000)
    bet: int = Field(default=0, ge=0, le=100000000000)

class OpenBonus(BaseModel):
    payout: int = Field(ge=0, le=100000000000)


def fetch(db, streamer_id, hunt_id):
    h = db.query(BonusHunt).filter(BonusHunt.id == hunt_id, BonusHunt.streamer_id == streamer_id).first()
    if not h: raise HTTPException(404, "Bonus hunt not found")
    return h


def details(h, public=False):
    settings = h.settings or {}
    entries = settings.get("entries", [])
    result = {"id": h.id, "title": h.title, "status": h.status,
              "starting_balance": h.starting_balance, "total_cost": h.total_wager,
              "total_payout": h.total_win, "profit": h.total_win-h.total_wager,
              "total_bonuses": len(entries), "opened_bonuses": sum(e.get("payout") is not None for e in entries),
              "break_even_multiplier": round(h.total_wager / sum(e["bet"] for e in entries if e.get("bet", 0) > 0), 2) if any(e.get("bet", 0) > 0 for e in entries) else None,
              "entries": entries, "created_at": h.created_at}
    if not public: result["overlay_token"] = settings.get("overlay_token")
    return result

@router.get("")
def list_hunts(account: DashboardAccount = Depends(viewer), db: Session = Depends(get_db)):
    return {"hunts": [details(h) for h in db.query(BonusHunt).filter(BonusHunt.streamer_id == account.streamer_id).order_by(BonusHunt.id.desc()).limit(50).all()]}

@router.post("")
def create(data: NewHunt, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h = BonusHunt(streamer_id=account.streamer_id, title=data.title.strip(), starting_balance=data.starting_balance,
                  current_balance=data.starting_balance, status="planned", settings={"entries": [], "overlay_token":secrets.token_urlsafe(24)})
    db.add(h); db.commit(); db.refresh(h)
    return details(h)

@router.get("/{hunt_id}")
def get_hunt(hunt_id: int, account: DashboardAccount = Depends(viewer), db: Session = Depends(get_db)):
    return details(fetch(db, account.streamer_id, hunt_id))

@router.post("/{hunt_id}/bonuses")
def add_bonus(hunt_id: int, data: NewBonus, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h = fetch(db, account.streamer_id, hunt_id)
    if h.status == "completed": raise HTTPException(409, "Completed hunt cannot be edited")
    settings = dict(h.settings or {}); entries = list(settings.get("entries", []))
    entries.append({"id": secrets.token_hex(6), "slot": data.slot.strip(), "cost":data.cost, "bet":data.bet, "payout":None})
    settings["entries"] = entries; h.settings = settings
    h.total_wager = sum(e["cost"] for e in entries); h.total_bonuses=len(entries)
    db.commit(); db.refresh(h); return details(h)

@router.post("/{hunt_id}/bonuses/{entry_id}/open")
def open_bonus(hunt_id: int, entry_id: str, data: OpenBonus, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h=fetch(db, account.streamer_id, hunt_id)
    if h.status == "completed": raise HTTPException(409, "Completed hunt cannot be edited")
    settings=dict(h.settings or {}); entries=list(settings.get("entries", []))
    target=next((e for e in entries if e["id"]==entry_id),None)
    if not target: raise HTTPException(404,"Bonus not found")
    target["payout"]=data.payout; settings["entries"]=entries; h.settings=settings
    h.total_win=sum(e["payout"] or 0 for e in entries); h.opened_bonuses=sum(e["payout"] is not None for e in entries)
    db.commit(); db.refresh(h); return details(h)

@router.delete("/{hunt_id}/bonuses/{entry_id}")
def remove_bonus(hunt_id: int, entry_id: str, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h=fetch(db, account.streamer_id,hunt_id)
    if h.status == "completed": raise HTTPException(409,"Completed hunt cannot be edited")
    settings=dict(h.settings or {}); entries=list(settings.get("entries", []))
    filtered=[e for e in entries if e["id"]!=entry_id]
    if len(filtered)==len(entries): raise HTTPException(404,"Bonus not found")
    settings["entries"]=filtered; h.settings=settings; h.total_bonuses=len(filtered)
    h.opened_bonuses=sum(e["payout"] is not None for e in filtered)
    h.total_wager=sum(e["cost"] for e in filtered); h.total_win=sum(e["payout"] or 0 for e in filtered)
    db.commit(); return details(h)

@router.patch("/{hunt_id}/status")
def set_status(hunt_id: int, data: HuntStatus, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    h=fetch(db, account.streamer_id,hunt_id)
    if data.status not in ("planned","active","completed"): raise HTTPException(400,"Invalid hunt status")
    h.status=data.status
    if data.status=="active" and not h.started_at: h.started_at=datetime.now(timezone.utc)
    if data.status=="completed": h.completed_at=datetime.now(timezone.utc)
    db.commit(); return details(h)

@router.get("/overlay/{token}")
def overlay(token: str, db: Session = Depends(get_db)):
    # Tokens are intentionally unguessable. No private usernames or data are exposed.
    from backend.app.models.streamer import Streamer
    for h in db.query(BonusHunt).join(Streamer, Streamer.id == BonusHunt.streamer_id).filter(Streamer.is_active.is_(True), BonusHunt.is_public.is_(True)).order_by(BonusHunt.id.desc()).limit(1000):
        if secrets.compare_digest((h.settings or {}).get("overlay_token", ""), token): return details(h, public=True)
    raise HTTPException(404,"Overlay not found")
