from backend.app.database.connection import SessionLocal
from backend.app.models.kick_connection import KickConnection
from backend.app.models.streamer import Streamer

db = SessionLocal()

try:
    streamer = db.query(Streamer).filter(
        Streamer.slug == "development"
    ).first()

    if streamer is None:
        print("Development streamer not found.")
    else:
        connection = db.query(KickConnection).filter(
            KickConnection.streamer_id == streamer.id
        ).first()

        print("Streamer:", streamer.slug)
        print("Kick connected:", bool(connection and connection.is_connected))
        print("Kick username:", connection.kick_username if connection else None)
        print("Kick channel ID configured:", bool(streamer.kick_channel_id))
        print("Granted scopes:", connection.scopes if connection else None)

finally:
    db.close()
