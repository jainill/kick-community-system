from backend.app.database.connection import SessionLocal
from backend.app.models.giveaway import Giveaway
from backend.app.models.streamer import Streamer
from backend.app.services.giveaway_service import enter_giveaway

db = SessionLocal()

try:
    streamer = db.query(Streamer).filter(
        Streamer.slug == "development"
    ).first()

    if streamer is None:
        print("ERROR: Development streamer not found.")
        raise SystemExit(1)

    active = db.query(Giveaway).filter(
        Giveaway.streamer_id == streamer.id,
        Giveaway.is_active.is_(True),
    ).count()

    print("Active giveaways:", active)

    if active:
        print("An active giveaway exists. Skipping this test.")
    else:
        result = enter_giveaway(
            db=db,
            streamer_id=streamer.id,
            kick_username="slayersguy",
            message="ordinary chat message",
        )

        print("Giveaway handler result:", repr(result))

        if result is not None:
            raise SystemExit("FAILED: Unexpected giveaway response.")

        print("SUCCESS: No active giveaway produces no chat response.")

finally:
    db.close()
