
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    JSON,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    event_id = Column(String(100), nullable=False)
    subscription_id = Column(String(100), nullable=True)

    event_type = Column(String(100), nullable=False)

    status = Column(
        String(20),
        default="pending",
        nullable=False,
        index=True,
    )

    payload = Column(JSON, nullable=False)

    processing_attempts = Column(
        Integer,
        default=0,
        nullable=False,
    )

    max_attempts = Column(
        Integer,
        default=3,
        nullable=False,
    )

    last_error = Column(Text, nullable=True)

    next_retry_at = Column(DateTime(timezone=True), nullable=True)

    received_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    processed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "event_id",
            name="uq_streamer_webhook_event",
        ),
    )
