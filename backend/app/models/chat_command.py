
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class ChatCommand(Base):
    __tablename__ = "chat_commands"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    name = Column(String(50), nullable=False)
    aliases = Column(JSON, nullable=False, default=list)

    description = Column(String(255), nullable=True)
    response = Column(String(2000), nullable=True)

    permission = Column(
        String(30),
        default="viewer",
        nullable=False,
    )

    cooldown_seconds = Column(
        Integer,
        default=0,
        nullable=False,
    )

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

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "name",
            name="uq_streamer_command_name",
        ),
    )
