
from sqlalchemy import (
    Column,
    Integer,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class PointsAccount(Base):
    __tablename__ = "points_accounts"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    balance = Column(
        Integer,
        default=0,
        nullable=False,
    )

    lifetime_earned = Column(
        Integer,
        default=0,
        nullable=False,
    )

    lifetime_spent = Column(
        Integer,
        default=0,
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
            "user_id",
            name="uq_streamer_points_account",
        ),
        CheckConstraint(
            "balance >= 0",
            name="ck_points_balance_nonnegative",
        ),
        CheckConstraint(
            "lifetime_earned >= 0 AND lifetime_spent >= 0",
            name="ck_points_lifetime_nonnegative",
        ),
    )
