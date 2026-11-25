
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class GiveawayEntry(Base):
    __tablename__ = "giveaway_entries"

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

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    kick_username = Column(String(100), nullable=False)
    kick_user_id = Column(String(64), nullable=True, index=True)

    kick_message_id = Column(String(100), nullable=True)

    entry_number = Column(Integer, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "kick_message_id",
            name="uq_streamer_giveaway_message",
        ),
    )
