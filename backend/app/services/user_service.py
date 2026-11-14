
from sqlalchemy.orm import Session
from backend.app.models.user import User
from backend.app.schemas.user import UserRegistration


def register_user(db: Session, registration: UserRegistration):
    # Check whether this Discord account already exists
    existing_discord = db.query(User).filter(
        User.discord_id == registration.discord_id
    ).first()

    if existing_discord:
        return {
            "success": False,
            "message": "This Discord account is already registered."
        }

    # Check for an existing Kick username (case-insensitive)
    duplicate_kick = db.query(User).filter(
        User.kick_username.ilike(registration.kick_username)
    ).first()

    # Check for an existing Rainbet username (case-insensitive)
    duplicate_rainbet = db.query(User).filter(
        User.rainbet_username.ilike(registration.rainbet_username)
    ).first()

    # Decide registration status
    status = (
        "review"
        if duplicate_kick or duplicate_rainbet
        else "approved"
    )

    new_user = User(
        discord_id=registration.discord_id,
        kick_username=registration.kick_username,
        rainbet_username=registration.rainbet_username,
        status=status
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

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
