
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Text,
    JSON,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    notification_id = Column(
        Integer,
        ForeignKey("discord_notifications.id"),
        nullable=True,
        index=True,
    )

    event_type = Column(String(50), nullable=False)

    idempotency_key = Column(
        String(150),
        nullable=False,
    )

    destination_guild_id = Column(String(32), nullable=False)
    destination_channel_id = Column(String(32), nullable=False)

    message_content = Column(Text, nullable=False)

    status = Column(
        String(20),
        default="pending",
        nullable=False,
        index=True,
    )

    attempts = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)

    last_error = Column(Text, nullable=True)

    discord_message_id = Column(String(32), nullable=True)

    payload = Column(JSON, nullable=True)

    next_retry_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    delivered_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "idempotency_key",
            name="uq_streamer_notification_idempotency",
        ),
    )
