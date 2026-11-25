from sqlalchemy import (
    Column,
    Integer,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func
from sqlalchemy import DateTime

from backend.app.database.base import Base


class CommunityPoints(Base):
    __tablename__ = "community_points"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id", ondelete="CASCADE"),
        nullable=False,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    points = Column(Integer, nullable=False, default=0, server_default="0")

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "user_id",
            name="uq_community_points_streamer_user",
        ),
        Index("ix_community_points_leaderboard", "streamer_id", "points"),
    )
