from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey,
    UniqueConstraint, Index, false,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class StreamerChatSettings(Base):
    __tablename__ = "streamer_chat_settings"

    id = Column(Integer, primary_key=True)
    streamer_id = Column(
        Integer, ForeignKey("streamers.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    slot_command = Column(String(30), nullable=False, default="!sc")
    slot_command_enabled = Column(Boolean, nullable=False, default=True)
    cooldown_minutes = Column(Integer, nullable=False, default=60, server_default="60")
    prevent_duplicate_slots = Column(Boolean, nullable=False, default=False, server_default=false())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(),
                        onupdate=func.now(), nullable=False)


class SlotRequest(Base):
    __tablename__ = "slot_requests"

    id = Column(Integer, primary_key=True, index=True)
    streamer_id = Column(
        Integer, ForeignKey("streamers.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    kick_username = Column(String(100), nullable=False)
    slot_name = Column(String(150), nullable=False)
    kick_message_id = Column(String(100), nullable=True)
    status = Column(String(20), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now(),
                        nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_slot_queue_order", "streamer_id", "status", "created_at"),
    )


class SlotCooldown(Base):
    """Last accepted slot request, retained after old queue history is cleared."""
    __tablename__ = "slot_cooldowns"
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey("streamers.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    last_request_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        UniqueConstraint("streamer_id", "user_id", name="uq_slot_cooldowns_streamer_user"),
    )
