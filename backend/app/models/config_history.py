
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    JSON,
    Text,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class ConfigHistory(Base):
    __tablename__ = "config_history"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    action = Column(
        String(20),
        nullable=False,
    )

    schema_version = Column(
        String(20),
        nullable=False,
    )

    file_name = Column(String(255), nullable=True)

    changes_summary = Column(JSON, nullable=True)

    status = Column(
        String(20),
        default="completed",
        nullable=False,
    )

    error_message = Column(Text, nullable=True)

    performed_by_user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
