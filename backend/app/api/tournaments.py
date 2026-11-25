"""Manual score tournaments, tenant isolation and public token-gated OBS data."""
from datetime import datetime, timezone
import secrets
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.app.api.auth_dependencies import require_roles, require_owner_or_admin
from backend.app.database.dependencies import get_db
from backend.app.models.tournament import Tournament
from backend.app.models.tournament_participant import TournamentParticipant
from backend.app.models.dashboard_account import DashboardAccount

router = APIRouter(prefix="/tournaments", tags=["Tournaments"])
reader=require_roles("owner","admin","moderator")

class NewTournament(BaseModel):
    title: str = Field(min_length=1,max_length=150)
    max_participants: int = Field(default=16, ge=2,le=128)

class NewParticipant(BaseModel):
    kick_username: str = Field(min_length=1,max_length=100)

class MatchResult(BaseModel):
    winner_id: int
    score_a: int = Field(default=0,ge=0,le=1000000000)
    score_b: int = Field(default=0,ge=0,le=1000000000)

def lookup(db,streamer_id,id):
    t=db.query(Tournament).filter(Tournament.id==id,Tournament.streamer_id==streamer_id).first()
    if not t: raise HTTPException(404,"Tournament not found")
    return t

def render(db,t,public=False):
    players=db.query(TournamentParticipant).filter(TournamentParticipant.streamer_id==t.streamer_id,TournamentParticipant.tournament_id==t.id).order_by(TournamentParticipant.id).all()
    settings=t.tournament_settings or {}
    result={"id":t.id,"title":t.title,"status":t.status,"max_participants":t.max_participants,
      "participants":[{"id":p.id,"kick_username":p.kick_username,"placement":p.placement,"score":p.score} for p in players],
      "rounds":settings.get("rounds", []),"champion_id":settings.get("champion_id")}
    if not public: result["overlay_token"]=settings.get("overlay_token")
    return result

@router.get("")
def list_all(account: DashboardAccount=Depends(reader),db:Session=Depends(get_db)):
    return {"tournaments":[render(db,t) for t in db.query(Tournament).filter(Tournament.streamer_id==account.streamer_id).order_by(Tournament.id.desc()).limit(50)]}

@router.post("")
def create(data:NewTournament,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    t=Tournament(streamer_id=account.streamer_id,title=data.title.strip(),max_participants=data.max_participants,status="draft",
      tournament_settings={"rounds":[],"overlay_token":secrets.token_urlsafe(24)})
    db.add(t);db.commit();db.refresh(t);return render(db,t)

@router.get("/{id}")
def get(id:int,account:DashboardAccount=Depends(reader),db:Session=Depends(get_db)):
    return render(db,lookup(db,account.streamer_id,id))

@router.post("/{id}/participants")
def add_player(id:int,data:NewParticipant,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    t=lookup(db,account.streamer_id,id)
    if t.status!="draft": raise HTTPException(409,"Registration is closed")
    count=db.query(TournamentParticipant).filter_by(tournament_id=id,streamer_id=account.streamer_id).count()
    if count >= t.max_participants: raise HTTPException(409,"Tournament is full")
    username=data.kick_username.strip()
    existing=db.query(TournamentParticipant).filter_by(tournament_id=id,streamer_id=account.streamer_id).all()
    if any(p.kick_username.casefold()==username.casefold() for p in existing): raise HTTPException(409,"Already entered")
    p=TournamentParticipant(streamer_id=account.streamer_id,tournament_id=id,kick_username=username,status="registered")
    db.add(p);db.commit();return render(db,t)

@router.delete("/{id}/participants/{player_id}")
def remove_player(id:int,player_id:int,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    t=lookup(db,account.streamer_id,id)
    if t.status!="draft": raise HTTPException(409,"Can remove participants only before starting")
    p=db.query(TournamentParticipant).filter_by(id=player_id,tournament_id=id,streamer_id=account.streamer_id).first()
    if not p: raise HTTPException(404,"Participant not found")
    db.delete(p);db.commit();return render(db,t)

def make_round(ids,number):
    matches=[]
    for index in range(0,len(ids),2):
        a=ids[index];b=ids[index+1] if index+1<len(ids) else None
        matches.append({"id":f"r{number}m{index//2+1}","a":a,"b":b,"winner":a if b is None else None,"score_a":None,"score_b":None})
    return {"number":number,"matches":matches}

@router.post("/{id}/start")
def start(id:int,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    t=lookup(db,account.streamer_id,id)
    if t.status!="draft":raise HTTPException(409,"Already started")
    players=db.query(TournamentParticipant).filter_by(tournament_id=id,streamer_id=account.streamer_id).order_by(TournamentParticipant.id).all()
    if len(players)<2:raise HTTPException(400,"At least two participants required")
    settings=dict(t.tournament_settings or {});settings["rounds"]=[make_round([p.id for p in players],1)]
    t.tournament_settings=settings;t.status="active";t.starts_at=datetime.now(timezone.utc)
    db.commit();return render(db,t)

@router.post("/{id}/matches/{match_id}/result")
def result(id:int,match_id:str,data:MatchResult,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    t=lookup(db,account.streamer_id,id)
    if t.status!="active":raise HTTPException(409,"Tournament is not active")
    settings=dict(t.tournament_settings or {});rounds=list(settings.get("rounds",[]));latest=dict(rounds[-1]);matches=[dict(m) for m in latest["matches"]]
    match=next((m for m in matches if m["id"]==match_id),None)
    if not match:raise HTTPException(404,"Match not in current round")
    if match["b"] is None:raise HTTPException(409,"Bye automatically advanced")
    if match["winner"] is not None:raise HTTPException(409,"Match already completed")
    if data.winner_id not in (match["a"],match["b"]):raise HTTPException(400,"Winner must be a participant in this match")
    match.update(winner=data.winner_id,score_a=data.score_a,score_b=data.score_b)
    latest["matches"]=matches;rounds[-1]=latest
    if all(m["winner"] is not None for m in matches):
        winners=[m["winner"] for m in matches]
        if len(winners)==1:
            t.status="completed";t.completed_at=datetime.now(timezone.utc);settings["champion_id"]=winners[0]
            player=db.query(TournamentParticipant).filter_by(id=winners[0],tournament_id=id,streamer_id=account.streamer_id).first()
            if player:player.placement=1
        else:rounds.append(make_round(winners,len(rounds)+1))
    settings["rounds"]=rounds;t.tournament_settings=settings;db.commit();return render(db,t)

@router.get("/overlay/{token}")
def overlay(token:str,db:Session=Depends(get_db)):
    from backend.app.models.streamer import Streamer
    for t in db.query(Tournament).join(Streamer, Streamer.id==Tournament.streamer_id).filter(Streamer.is_active.is_(True),Tournament.is_public.is_(True)).order_by(Tournament.id.desc()).limit(1000):
        if secrets.compare_digest((t.tournament_settings or {}).get("overlay_token", ""),token):return render(db,t,public=True)
    raise HTTPException(404,"Overlay not found")
