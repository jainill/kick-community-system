
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Boolean,
    JSON,
    Text,
    CheckConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class BonusHunt(Base):
    __tablename__ = "bonus_hunts"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    title = Column(String(150), nullable=False)

    status = Column(
        String(20),
        default="planned",
        nullable=False,
        index=True,
    )

    starting_balance = Column(Integer, nullable=False, default=0)
    current_balance = Column(Integer, nullable=False, default=0)

    total_bonuses = Column(Integer, nullable=False, default=0)
    opened_bonuses = Column(Integer, nullable=False, default=0)

    total_wager = Column(Integer, nullable=False, default=0)
    total_win = Column(Integer, nullable=False, default=0)

    is_public = Column(
        Boolean,
        default=True,
        nullable=False,
    )

    settings = Column(JSON, nullable=True)

    notes = Column(Text, nullable=True)

    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
    )

    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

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
        CheckConstraint(
            "starting_balance >= 0 AND current_balance >= 0",
            name="ck_bonus_hunt_balance_nonnegative",
        ),
        CheckConstraint(
            "total_bonuses >= 0 AND opened_bonuses >= 0",
            name="ck_bonus_hunt_bonus_count_nonnegative",
        ),
        CheckConstraint(
            "total_wager >= 0 AND total_win >= 0",
            name="ck_bonus_hunt_amounts_nonnegative",
        ),
    )
