import os
from pathlib import Path
from dotenv import dotenv_values

from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer
from backend.app.models.kick_connection import KickConnection

db = SessionLocal()

try:
    streamer = db.query(Streamer).filter(
        Streamer.slug == "development"
    ).first()

    connection = db.query(KickConnection).filter(
        KickConnection.streamer_id == streamer.id
    ).first()

    flag = dotenv_values(Path.cwd() / ".env").get(
        "KCMS_ALLOW_BROADCASTER_SLOT_TEST"
    )

    print("Development test flag:", flag)
    print("Kick connection active:", connection.is_connected)
    print(
        "Kick channel matches connected account:",
        str(streamer.kick_channel_id) == str(connection.kick_user_id)
    )
finally:
    db.close()
