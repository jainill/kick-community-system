"""Slot battle arena: tenant-scoped X-multiplier elimination brackets."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import secrets
from decimal import Decimal
from pydantic import BaseModel, Field
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from sqlalchemy import or_
from backend.app.api.auth_dependencies import require_roles, require_owner_or_admin

# Operational Moderators can run live sessions, not configure or erase them.
require_operational_roles = require_roles("owner", "admin", "moderator")
from backend.app.database.dependencies import get_db
from backend.app.models.tournament import Tournament
from backend.app.models.tournament_participant import TournamentParticipant
from backend.app.models.dashboard_account import DashboardAccount

router = APIRouter(prefix="/tournaments", tags=["Tournaments"])
reader = require_roles("owner", "admin", "moderator")
from backend.app.services.tournament_league import league_round, standings, MAX_LEAGUE_PLAYERS
MAX = 100000000000

def amount(value):
    return Decimal(str(value or 0))

def stored(value):
    return str(amount(value).quantize(Decimal("0.01")))

def num(value):
    return float(amount(value))

class NewTournament(BaseModel):
    format: Literal["knockout", "league"] = "knockout"
    title: str = Field(min_length=1, max_length=150)
    max_participants: int = Field(default=16, ge=2, le=128)
    currency: str = Field(default="", max_length=12)

class NewParticipant(BaseModel):
    kick_username: str = Field(min_length=1, max_length=100)
    slot: str = Field(min_length=1, max_length=150)
    bet: Decimal = Field(gt=0, le=MAX, decimal_places=2)
    provider: str = Field(default="", max_length=100)

class UpdateParticipant(NewParticipant):
    pass

class MoveParticipant(BaseModel):
    direction: str

class BattleResult(BaseModel):
    payout_a: Decimal = Field(ge=0, le=MAX, decimal_places=2)
    payout_b: Decimal = Field(ge=0, le=MAX, decimal_places=2)

class TournamentOptions(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    currency: str = Field(default="", max_length=12)
    description: str = Field(default="", max_length=1500)
    is_public: bool = True

class ArchiveTournament(BaseModel):
    archived: bool

class TournamentStatus(BaseModel):
    action: Literal["close", "reopen"]

def lookup(db, streamer_id, tournament_id, lock=False):
    q = db.query(Tournament).filter_by(id=tournament_id, streamer_id=streamer_id)
    t = (q.with_for_update() if lock else q).first()
    if t is None: raise HTTPException(404, "Tournament not found")
    return t

def players_of(db, t):
    return db.query(TournamentParticipant).filter_by(streamer_id=t.streamer_id, tournament_id=t.id).all()

def ordered_players(db, t):
    players = players_of(db, t)
    order = (t.tournament_settings or {}).get("order", [])
    indices = {value: i for i, value in enumerate(order)}
    return sorted(players, key=lambda p: (indices.get(p.id, len(indices)), p.id))

def player_data(p):
    meta = p.result_data or {}
    return {"id": p.id, "kick_username": p.kick_username, "slot": meta.get("slot", ""),
            "bet": num(meta.get("bet", 0)), "provider": meta.get("provider", ""),
            "placement": p.placement, "score": p.score}

def render(db, t, public=False):
    settings = t.tournament_settings or {}
    result = {"id": t.id, "title": t.title, "status": t.status,
              "max_participants": t.max_participants,
              "participants": [player_data(p) for p in ordered_players(db, t)],
              "rounds": deepcopy(settings.get("rounds", [])),
              "champion_id": settings.get("champion_id"),
              "currency": settings.get("currency", ""), "description": t.description or "",
              "is_public": t.is_public, "archived": bool(settings.get("archived", False)), "history_hidden": bool(settings.get("history_hidden", False)),
              "started_at": t.starts_at, "completed_at": t.completed_at}
    result["format"] = settings.get("format", "knockout")
    if result["format"] == "league":
        result["standings"] = standings([p["id"] for p in result["participants"]], result["rounds"])
    if not public: result["overlay_token"] = settings.get("overlay_token")
    return result

@router.get("")
def list_all(account: DashboardAccount = Depends(reader), db: Session = Depends(get_db)):
    since=datetime.now(timezone.utc)-timedelta(days=30)
    q=db.query(Tournament).filter_by(streamer_id=account.streamer_id).filter(or_(Tournament.status.notin_(['completed','closed']),Tournament.completed_at.is_(None),Tournament.completed_at>=since))
    return {"tournaments": [render(db, t) for t in q.order_by(Tournament.id.desc()).limit(100).all()]}

@router.post("")
def create(data: NewTournament, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    if not data.title.strip(): raise HTTPException(422, "Tournament title cannot be blank")
    if data.format == "league" and data.max_participants > MAX_LEAGUE_PLAYERS: raise HTTPException(422, "League supports at most 16 players")
    t = Tournament(streamer_id=account.streamer_id, title=data.title.strip(), max_participants=data.max_participants,
                   status="draft", tournament_settings={"rounds": [], "order": [], "format": data.format, "currency": data.currency.strip(),
                                                       "overlay_token": secrets.token_urlsafe(24)})
    db.add(t); db.commit(); db.refresh(t); return render(db, t)

@router.get("/overlay/{token}")
def overlay(token: str, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    from backend.app.models.streamer import Streamer
    for t in db.query(Tournament).join(Streamer, Streamer.id == Tournament.streamer_id).filter(Streamer.is_active.is_(True), Tournament.is_public.is_(True)).order_by(Tournament.id.desc()).limit(1000):
        if secrets.compare_digest((t.tournament_settings or {}).get("overlay_token", ""), token): return render(db, t, public=True)
    raise HTTPException(404, "Overlay not found")

@router.get("/{id}")
def get(id: int, account: DashboardAccount = Depends(reader), db: Session = Depends(get_db)):
    return render(db, lookup(db, account.streamer_id, id))

@router.patch("/{id}/options")
def change_options(id: int, data: TournamentOptions, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status in ("completed", "closed"): raise HTTPException(409, "Reopen tournament to edit")
    if not data.title.strip(): raise HTTPException(422, "Tournament title cannot be blank")
    settings = deepcopy(t.tournament_settings or {})
    settings["currency"] = data.currency.strip()
    t.tournament_settings = settings; t.title = data.title.strip(); t.description = data.description.strip(); t.is_public = data.is_public
    db.commit(); return render(db, t)

@router.patch("/{id}/archive")
def archive(id: int, data: ArchiveTournament, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status not in ("completed", "closed"): raise HTTPException(409, "Close tournament before archiving")
    settings = deepcopy(t.tournament_settings or {}); settings["archived"] = data.archived
    t.tournament_settings = settings; db.commit(); return render(db, t)

@router.post("/{id}/participants")
def add_player(id: int, data: NewParticipant, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status != "draft": raise HTTPException(409, "Registration is closed")
    players = players_of(db, t)
    if len(players) >= t.max_participants: raise HTTPException(409, "Tournament is full")
    name = data.kick_username.strip(); slot = data.slot.strip()
    if not name or not slot: raise HTTPException(422, "Username and slot are required")
    if any(p.kick_username.casefold() == name.casefold() for p in players): raise HTTPException(409, "Username already entered")
    p = TournamentParticipant(streamer_id=t.streamer_id, tournament_id=id, kick_username=name,
                              result_data={"slot": slot, "bet": stored(data.bet), "provider": data.provider.strip()}, status="registered")
    db.add(p); db.flush()
    settings = deepcopy(t.tournament_settings or {}); settings.setdefault("order", [x.id for x in sorted(players, key=lambda x: x.id)]).append(p.id)
    t.tournament_settings = settings; db.commit(); return render(db, t)

@router.patch("/{id}/participants/{player_id}")
def edit_player(id: int, player_id: int, data: UpdateParticipant, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status not in ("draft", "active"): raise HTTPException(409, "Reopen tournament to edit participants")
    p = next((p for p in players_of(db, t) if p.id == player_id), None)
    if p is None: raise HTTPException(404, "Participant not found")
    if not data.kick_username.strip() or not data.slot.strip(): raise HTTPException(422, "Username and slot are required")
    if any(x.id != p.id and x.kick_username.casefold() == data.kick_username.strip().casefold() for x in players_of(db, t)):
        raise HTTPException(409, "Username already entered")
    previous_bet = amount((p.result_data or {}).get("bet"))
    if data.bet != previous_bet and t.status != "draft":
        rounds = (t.tournament_settings or {}).get("rounds", [])
        if any(m.get("winner") is not None and m.get("b") is not None and p.id in (m.get("a"), m.get("b")) for r in rounds for m in r.get("matches", [])):
            raise HTTPException(409, "Undo this player's recorded results before changing their bet")
    p.kick_username = data.kick_username.strip()
    p.result_data = {"slot": data.slot.strip(), "bet": stored(data.bet), "provider": data.provider.strip()}
    db.commit(); return render(db, t)

@router.delete("/{id}/participants/{player_id}")
def remove_player(id: int, player_id: int, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status != "draft": raise HTTPException(409, "Can remove participants only before starting")
    p = next((p for p in players_of(db, t) if p.id == player_id), None)
    if p is None: raise HTTPException(404, "Participant not found")
    settings = deepcopy(t.tournament_settings or {})
    settings["order"] = [x for x in settings.get("order", []) if x != p.id]
    t.tournament_settings = settings
    db.delete(p); db.commit(); return render(db, t)

@router.patch("/{id}/status")
def change_status(id: int, data: TournamentStatus, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    settings = deepcopy(t.tournament_settings or {})
    if data.action == "close":
        if t.status == "closed": raise HTTPException(409, "Already closed")
        if t.status == "completed":
            # Already in history; preserve the completed result.
            return render(db, t)
        settings["closed_from"] = t.status
        t.status = "closed"; t.completed_at = datetime.now(timezone.utc)
    else:
        if t.status not in ("completed", "closed"):
            raise HTTPException(409, "Only finished or closed tournaments can be reopened")
        previous = settings.pop("closed_from", None)
        if previous == "draft" and not settings.get("rounds"):
            t.status = "draft"
        elif t.status == "closed" and not settings.get("rounds"):
            t.status = "draft"
        else:
            t.status = "active"
        t.completed_at = None
        settings["archived"] = False
        settings["history_hidden"] = False
    t.tournament_settings = settings
    db.commit()
    return render(db, t)

class HistoryVisibility(BaseModel):
    hidden: bool

@router.patch("/{id}/history")
def history_visibility(id: int, data: HistoryVisibility, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status not in ("closed", "completed"): raise HTTPException(409, "Finish or close tournament before removing it from history")
    settings = deepcopy(t.tournament_settings or {})
    settings["history_hidden"] = data.hidden
    t.tournament_settings = settings
    db.commit()
    return render(db, t)

@router.post("/history/clear")
def clear_finished_history(account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    tournaments = db.query(Tournament).filter(Tournament.streamer_id == account.streamer_id, Tournament.status.in_(["closed", "completed"])).all()
    changed = 0
    for t in tournaments:
        settings = deepcopy(t.tournament_settings or {})
        if not settings.get("history_hidden"):
            settings["history_hidden"] = True
            t.tournament_settings = settings
            changed += 1
    db.commit()
    return {"hidden": changed, "message": "Finished tournaments hidden from history; underlying results preserved"}

@router.post("/{id}/shuffle")
def shuffle(id: int, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status != "draft": raise HTTPException(409, "Shuffle only before starting")
    ids = [p.id for p in ordered_players(db, t)]
    secrets.SystemRandom().shuffle(ids)
    settings = deepcopy(t.tournament_settings or {}); settings["order"] = ids
    t.tournament_settings = settings; db.commit(); return render(db, t)

@router.post("/{id}/participants/{player_id}/move")
def move_player(id: int, player_id: int, data: MoveParticipant, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status != "draft": raise HTTPException(409, "Positions locked after starting")
    if data.direction not in ("up", "down"): raise HTTPException(422, "Invalid direction")
    ids = [p.id for p in ordered_players(db, t)]
    if player_id not in ids: raise HTTPException(404, "Participant not found")
    index = ids.index(player_id); other = index + (-1 if data.direction == "up" else 1)
    if 0 <= other < len(ids): ids[index], ids[other] = ids[other], ids[index]
    settings = deepcopy(t.tournament_settings or {}); settings["order"] = ids
    t.tournament_settings = settings; db.commit(); return render(db, t)

def make_round(ids, number):
    matches = []
    for i in range(0, len(ids), 2):
        a = ids[i]; b = ids[i + 1] if i + 1 < len(ids) else None
        matches.append({"id": f"r{number}m{i//2 + 1}", "a": a, "b": b,
                        "winner": a if b is None else None, "score_a": None, "score_b": None,
                        "payout_a": None, "payout_b": None})
    return {"number": number, "matches": matches}

@router.post("/{id}/start")
def start(id: int, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status != "draft": raise HTTPException(409, "Already started")
    players = ordered_players(db, t)
    if len(players) < 2: raise HTTPException(400, "At least two participants required")
    if any(not p.result_data or not p.result_data.get("slot") or amount(p.result_data.get("bet")) <= 0 for p in players):
        raise HTTPException(409, "Every participant needs a slot and positive bet before starting")
    settings = deepcopy(t.tournament_settings or {})
    if settings.get("format") == "league":
        try: settings["rounds"] = [league_round([p.id for p in players])]
        except ValueError as exc: raise HTTPException(422, str(exc)) from exc
    else: settings["rounds"] = [make_round([p.id for p in players], 1)]
    t.tournament_settings = settings; t.status = "active"; t.starts_at = datetime.now(timezone.utc)
    db.commit(); return render(db, t)

def award(db, t, match, payout_a, payout_b):
    ps = {p.id: p for p in players_of(db, t)}
    a = ps.get(match["a"]); b = ps.get(match["b"])
    if not a or not b: raise HTTPException(409, "Match participant missing")
    bet_a = amount((a.result_data or {}).get("bet")); bet_b = amount((b.result_data or {}).get("bet"))
    if bet_a <= 0 or bet_b <= 0: raise HTTPException(409, "Participant bet missing")
    # Compare as integer ratios, not rounded floating-point multipliers.
    left = payout_a * bet_b; right = payout_b * bet_a
    if left == right: raise HTTPException(409, "Multipliers are tied. Enter a tie-break payout to advance a winner")
    match.update(winner=a.id if left > right else b.id, payout_a=num(payout_a), payout_b=num(payout_b),
                 score_a=None, score_b=None,
                 multiplier_a=round(num(payout_a / bet_a), 4), multiplier_b=round(num(payout_b / bet_b), 4))

@router.post("/{id}/matches/{match_id}/result")
def result(id: int, match_id: str, data: BattleResult, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status != "active": raise HTTPException(409, "Tournament is not active")
    settings = deepcopy(t.tournament_settings or {}); rounds = settings.get("rounds", [])
    if not rounds: raise HTTPException(409, "No active round")
    match = next((m for m in rounds[-1]["matches"] if m["id"] == match_id), None)
    if match is None: raise HTTPException(404, "Match not in current round")
    if match["b"] is None: raise HTTPException(409, "Bye automatically advanced")
    if match["winner"] is not None: raise HTTPException(409, "Match already completed; undo it before correction")
    award(db, t, match, data.payout_a, data.payout_b)
    if all(m["winner"] is not None for m in rounds[-1]["matches"]):
        winners = [m["winner"] for m in rounds[-1]["matches"]]
        if settings.get("format") == "league":
            rows = standings([p.id for p in players_of(db, t)], rounds)
            leaders = [r for r in rows if r["rank"] == 1]
            settings["champion_id"] = leaders[0]["id"] if len(leaders) == 1 else None
            by_id = {r["id"]: r for r in rows}
            for p in players_of(db, t): p.placement = by_id[p.id]["rank"]
            t.status = "completed"; t.completed_at = datetime.now(timezone.utc)
        elif len(winners) == 1:
            t.status = "completed"; t.completed_at = datetime.now(timezone.utc); settings["champion_id"] = winners[0]
            champion = next((p for p in players_of(db, t) if p.id == winners[0]), None)
            if champion: champion.placement = 1
        else:
            rounds.append(make_round(winners, len(rounds) + 1))
    t.tournament_settings = settings; db.commit(); return render(db, t)

@router.post("/{id}/matches/{match_id}/undo")
def undo_result(id: int, match_id: str, account: DashboardAccount = Depends(require_operational_roles), db: Session = Depends(get_db)):
    t = lookup(db, account.streamer_id, id, lock=True)
    if t.status not in ("active", "completed"): raise HTTPException(409, "Reopen tournament before correcting results")
    settings = deepcopy(t.tournament_settings or {}); rounds = settings.get("rounds", [])
    if not rounds: raise HTTPException(409, "No rounds found")
    target_index = next((i for i, r in enumerate(rounds) if any(m["id"] == match_id for m in r["matches"])), None)
    if target_index is None: raise HTTPException(404, "Match not found")
    if target_index < len(rounds) - 2: raise HTTPException(409, "Later rounds have progressed; cannot undo this result")
    if target_index == len(rounds) - 2:
        if any(m["b"] is not None and m["winner"] is not None for m in rounds[-1]["matches"]):
            raise HTTPException(409, "Undo results in later round first")
        rounds.pop()
    match = next(m for m in rounds[-1]["matches"] if m["id"] == match_id)
    if match["b"] is None: raise HTTPException(409, "Cannot undo bye")
    if match["winner"] is None: raise HTTPException(409, "Match has no result")
    for key in ("winner", "score_a", "score_b", "payout_a", "payout_b", "multiplier_a", "multiplier_b"):
        match[key] = None
    settings["champion_id"] = None
    t.status = "active"; t.completed_at = None
    for p in players_of(db, t): p.placement = None
    t.tournament_settings = settings; db.commit(); return render(db, t)
