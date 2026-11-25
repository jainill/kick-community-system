
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class SlotCall(Base):
    __tablename__ = "slot_calls"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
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
    kick_user_id = Column(String(64), nullable=True)

    slot_name = Column(String(150), nullable=False)

    status = Column(
        String(20),
        default="pending",
        nullable=False,
        index=True,
    )

    queue_position = Column(Integer, nullable=True)

    kick_message_id = Column(String(100), nullable=True)

    discord_notification_status = Column(
        String(20),
        default="pending",
        nullable=False,
    )

    notes = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "kick_message_id",
            name="uq_streamer_slot_call_message",
        ),
    )
