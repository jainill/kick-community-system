
from sqlalchemy.orm import Session

from backend.app.models.user import User
from backend.app.models.streamer import Streamer
from backend.app.schemas.user import UserRegistration


def register_user(
    db: Session,
    registration: UserRegistration,
    discord_guild_id: str
):
    # Resolve the streamer from the Discord server.
    streamer = db.query(Streamer).filter(
        Streamer.discord_guild_id == str(discord_guild_id),
        Streamer.is_active.is_(True)
    ).with_for_update().first()

    if not streamer:
        return {
            "success": False,
            "message": "This Discord server is not connected to an active streamer configuration."
        }

    existing_discord = db.query(User).filter(
        User.streamer_id == streamer.id,
        User.discord_id == registration.discord_id
    ).first()

    if existing_discord:
        return {
            "success": False,
            "message": "This Discord account is already registered."
        }

    duplicate_kick = db.query(User).filter(
        User.streamer_id == streamer.id,
        User.status != "deleted",
        User.kick_username.ilike(registration.kick_username)
    ).first()

    duplicate_rainbet = db.query(User).filter(
        User.streamer_id == streamer.id,
        User.status != "deleted",
        User.rainbet_username.ilike(registration.rainbet_username)
    ).first()

    status = (
        "review"
        if duplicate_kick or duplicate_rainbet
        else "approved"
    )

    new_user = User(
        streamer_id=streamer.id,
        discord_id=registration.discord_id,
        kick_username=registration.kick_username,
        rainbet_username=registration.rainbet_username,
        status=status,
        role="viewer"
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "message": (
            "Registration submitted for admin review."
            if status == "review"
            else "Registration completed successfully!"
        ),
        "user_id": new_user.id,
        "status": new_user.status,
        "duplicate_kick": bool(duplicate_kick),
        "duplicate_rainbet": bool(duplicate_rainbet)
    }
