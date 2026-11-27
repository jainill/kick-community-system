from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.slot_queue import StreamerChatSettings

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

        settings = db.query(StreamerChatSettings).filter(
            StreamerChatSettings.streamer_id == streamer.id
        ).first()

        print("Streamer ID:", streamer.id)
        print("Kick channel configured:", bool(streamer.kick_channel_id))
        print("Streamer active:", streamer.is_active)
        print("Viewer registered:", user is not None)
        print("Viewer status:", user.status if user else "N/A")
        print("Slot command:", settings.slot_command if settings else "default !sc")
        print("Slot command enabled:", settings.slot_command_enabled if settings else True)

finally:
    db.close()
