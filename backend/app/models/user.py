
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


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=True,
        index=True,
    )

    discord_id = Column(String(32), nullable=False, index=True)
    kick_username = Column(String(100), nullable=True)
    kick_user_id = Column(String(64), nullable=True)
    rainbet_username = Column(String(100), nullable=True)

    status = Column(
        String(20),
        default="approved",
        server_default="approved",
        nullable=False,
    )

    role = Column(
        String(20),
        default="viewer",
        server_default="viewer",
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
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
            "discord_id",
            name="uq_streamer_discord_user",
        ),
        UniqueConstraint(
            "streamer_id",
            "kick_user_id",
            name="uq_streamer_kick_user",
        ),
    )
