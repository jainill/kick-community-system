
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class DiscordNotification(Base):
    __tablename__ = "discord_notifications"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    event_type = Column(String(50), nullable=False)

    guild_id = Column(String(32), nullable=False)
    channel_id = Column(String(32), nullable=False)

    message_template = Column(String(2000), nullable=False)

    enabled = Column(
        Boolean,
        default=True,
        nullable=False,
    )

    options = Column(JSON, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
