
from sqlalchemy import (
    Column,
    Integer,
    DateTime,
    ForeignKey,
    JSON,
    String,
    Text,
    CheckConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class GiveawayDraw(Base):
    __tablename__ = "giveaway_draws"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    giveaway_id = Column(
        Integer,
        ForeignKey("giveaways.id"),
        nullable=False,
        index=True,
    )

    winners = Column(JSON, nullable=False)

    entry_count = Column(Integer, nullable=False)

    entry_snapshot = Column(JSON, nullable=False)

    snapshot_hash = Column(String(128), nullable=False)

    draw_method = Column(
        String(50),
        default="secrets",
        nullable=False,
    )

    drawn_by_user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
    )

    notes = Column(Text, nullable=True)

    drawn_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            "entry_count >= 0",
            name="ck_giveaway_draw_entry_count_nonnegative",
        ),
    )
