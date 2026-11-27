from backend.app.database.connection import SessionLocal
from backend.app.models.user import User
from backend.app.models.streamer import Streamer

db = SessionLocal()

try:
    streamer = db.query(Streamer).filter(
        Streamer.slug == "development"
    ).first()

    if streamer is None:
        print("ERROR: Development streamer not found.")
    else:
        user = db.query(User).filter(
            User.streamer_id == streamer.id,
            User.kick_username.ilike("slayersguy")
        ).first()

        if user:
            print("Kick username:", user.kick_username)
            print("Registration status:", user.status)
            print("Streamer:", streamer.slug)
        else:
            print("NOT REGISTERED: slayersguy")

finally:
    db.close()
