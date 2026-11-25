
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    JSON,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    category = Column(String(50), nullable=False)
    key = Column(String(100), nullable=False)

    value = Column(JSON, nullable=True)

    description = Column(String(255), nullable=True)

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "category",
            "key",
            name="uq_streamer_setting",
        ),
    )
