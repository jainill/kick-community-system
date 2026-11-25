
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class KickConnection(Base):
    __tablename__ = "kick_connections"

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            name="uq_kick_connections_streamer_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    kick_user_id = Column(String(64), nullable=True)
    kick_username = Column(String(100), nullable=True)

    access_token_encrypted = Column(Text, nullable=True)
    refresh_token_encrypted = Column(Text, nullable=True)

    token_expires_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    scopes = Column(Text, nullable=True)

    is_connected = Column(
        Boolean,
        default=False,
        nullable=False,
    )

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
