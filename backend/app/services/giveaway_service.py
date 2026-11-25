import hashlib
import json
import secrets
from datetime import datetime, timezone

from backend.app.models.giveaway import Giveaway
from backend.app.models.giveaway_entry import GiveawayEntry
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.user import User
from backend.app.models.system_setting import SystemSetting


def normalize_giveaway_keyword(value: str) -> str:
    value = value.strip().casefold()
    return value[1:] if value.startswith("!") else value



def giveaway_control(db, streamer_id: int, giveaway_id: int) -> dict:
    setting = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == "giveaway_control",
        SystemSetting.key == str(giveaway_id),
    ).first()
    value = setting.value if setting and isinstance(setting.value, dict) else {}
    return {"paused": bool(value.get("paused", False)),
            "excluded_ids": list(value.get("excluded_ids", []))}


def update_giveaway_control(db, streamer_id: int, giveaway_id: int, *, paused=None, excluded_ids=None):
    setting = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == "giveaway_control",
        SystemSetting.key == str(giveaway_id),
    ).with_for_update().first()
    if setting is None:
        setting = SystemSetting(streamer_id=streamer_id, category="giveaway_control",
                                key=str(giveaway_id), value={})
        db.add(setting)
    control = giveaway_control(db, streamer_id, giveaway_id)
    if paused is not None:
        control["paused"] = bool(paused)
    if excluded_ids is not None:
        control["excluded_ids"] = sorted(set(int(x) for x in excluded_ids))
    setting.value = control
    db.flush()
    return control

def configure_giveaway(db, streamer_id: int, keyword: str):
    keyword = keyword.strip()
    if not keyword:
        raise ValueError("Giveaway keyword cannot be empty.")

    db.query(Giveaway).filter(
        Giveaway.streamer_id == streamer_id,
        Giveaway.is_active.is_(True),
    ).update({"is_active": False}, synchronize_session=False)

    giveaway = Giveaway(
        streamer_id=streamer_id,
        keyword=keyword,
        is_active=True,
    )
    db.add(giveaway)
    db.commit()
    db.refresh(giveaway)
    return giveaway


def enter_giveaway(db, streamer_id: int, kick_username: str, message: str, kick_message_id: str = None):
    giveaway = db.query(Giveaway).filter(
        Giveaway.streamer_id == streamer_id,
        Giveaway.is_active.is_(True),
    ).order_by(Giveaway.id.desc()).first()

    if giveaway is None:
        return None

    if normalize_giveaway_keyword(message) != normalize_giveaway_keyword(giveaway.keyword):
        return None

    control = giveaway_control(db, streamer_id, giveaway.id)
    if control["paused"]:
        return "This giveaway is currently paused."

    user = db.query(User).filter(
        User.streamer_id == streamer_id,
        User.kick_username.ilike(kick_username),
        User.status == "approved",
    ).first()

    if user is None:
        return "You must register through Discord before entering."
    if user.id in control["excluded_ids"]:
        return "You are not eligible for this giveaway."

    existing = db.query(GiveawayEntry).filter(
        GiveawayEntry.giveaway_id == giveaway.id,
        GiveawayEntry.streamer_id == streamer_id,
        GiveawayEntry.user_id == user.id,
    ).first()

    if existing:
        return "You are already entered in this giveaway."

    entry = GiveawayEntry(
        giveaway_id=giveaway.id,
        streamer_id=streamer_id,
        user_id=user.id,
        kick_username=kick_username,
        kick_message_id=kick_message_id,
    )
    db.add(entry)
    db.commit()
    return "Your giveaway entry has been accepted!"


def draw_giveaway_winner(db, streamer_id: int, giveaway_id: int, winner_count: int = 1, reroll: bool = False):
    if not (1 <= winner_count <= 25):
        raise ValueError("Winner count must be between 1 and 25.")

    giveaway = db.query(Giveaway).filter(
        Giveaway.id == giveaway_id,
        Giveaway.streamer_id == streamer_id,
        # Active giveaways support repeated winner rounds. Historic ended giveaways
        # can still be rerolled for compatibility with previously recorded draws.

    ).with_for_update().first()
    if giveaway is None or (not giveaway.is_active and not reroll):
        raise ValueError("Active giveaway not found. Ended giveaways can only be rerolled.")

    earlier_draws = db.query(GiveawayDraw).filter(
        GiveawayDraw.giveaway_id == giveaway_id,
        GiveawayDraw.streamer_id == streamer_id,
    ).order_by(GiveawayDraw.id.asc()).all()
    if reroll and not earlier_draws:
        raise ValueError("There is no previous draw to reroll.")

    previous_winner_ids = {
        winner.get("user_id")
        for draw in earlier_draws
        for winner in (draw.winners or [])
        if isinstance(winner, dict)
    }
    excluded = set(giveaway_control(db, streamer_id, giveaway_id)["excluded_ids"])
    entries = db.query(GiveawayEntry).filter(
        GiveawayEntry.giveaway_id == giveaway_id,
        GiveawayEntry.streamer_id == streamer_id,
        GiveawayEntry.user_id.isnot(None),
    ).order_by(GiveawayEntry.id.asc()).all()

    snapshot = []
    seen = set()
    for entry in entries:
        if entry.user_id in seen or entry.user_id in excluded:
            continue
        seen.add(entry.user_id)
        user = db.query(User).filter(
            User.id == entry.user_id,
            User.streamer_id == streamer_id,
            User.status == "approved",
        ).first()
        if user:
            snapshot.append({"entry_id": entry.id, "user_id": user.id,
                             "kick_username": entry.kick_username,
                             "rainbet_username": user.rainbet_username})

    eligible = snapshot  # Repeat draws may choose earlier winners; only removed/excluded entries are ineligible.
    if len(eligible) < winner_count:
        raise ValueError(f"Only {len(eligible)} eligible participants remain; requested {winner_count} winners.")

    # secrets.SystemRandom.sample chooses unique winners without replacement.
    winners = secrets.SystemRandom().sample(eligible, winner_count)
    snapshot_json = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    snapshot_hash = hashlib.sha256(snapshot_json.encode("utf-8")).hexdigest()
    draw = GiveawayDraw(
        streamer_id=streamer_id, giveaway_id=giveaway_id, winners=winners,
        entry_count=len(snapshot), entry_snapshot=snapshot,
        snapshot_hash=snapshot_hash,
        draw_method="secrets_reroll" if reroll else "secrets_multiple",
    )
    giveaway.winner_user_id = winners[0]["user_id"]
    giveaway.winner_rainbet_username = winners[0]["rainbet_username"]
    # Drawing winners does NOT close entry collection or the active giveaway.
    # The streamer must explicitly end it using the End action.
    db.add(draw)
    db.commit()
    db.refresh(draw)
    return {
        "giveaway_id": giveaway.id, "draw_id": draw.id,
        "winners": winners,
        "winner_kick_username": winners[0]["kick_username"],
        "winner_rainbet_username": winners[0]["rainbet_username"],
        "total_entries": len(snapshot), "snapshot_hash": snapshot_hash,
        "reroll": reroll, "winner_count": len(winners),
    }
