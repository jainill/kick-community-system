from sqlalchemy import func
from backend.app.models.user import User


def handle_signup(db, streamer_id: int, kick_username: str) -> str:
    if not kick_username:
        return "Could not identify your Kick account."

    user = (
        db.query(User)
        .filter(
            User.streamer_id == streamer_id,
            func.lower(User.kick_username) == func.lower(kick_username),
            User.status != "deleted",
        )
        .first()
    )

    if user is None:
        return "You are not registered yet. Register through our Discord server."

    if user.status != "approved":
        return "Your registration is awaiting approval."

    return "Your Kick account is registered with this community!"
