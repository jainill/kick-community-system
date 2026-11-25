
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


class Tournament(Base):
    __tablename__ = "tournaments"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    title = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)

    status = Column(
        String(20),
        default="draft",
        nullable=False,
        index=True,
    )

    max_participants = Column(Integer, nullable=True)

    entry_fee = Column(Integer, default=0, nullable=False)

    prize_settings = Column(JSON, nullable=True)
    tournament_settings = Column(JSON, nullable=True)

    is_public = Column(
        Boolean,
        default=True,
        nullable=False,
    )

    registration_starts_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    registration_ends_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    starts_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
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

    __table_args__ = (
        CheckConstraint(
            "entry_fee >= 0",
            name="ck_tournament_entry_fee_nonnegative",
        ),
        CheckConstraint(
            "max_participants IS NULL OR max_participants > 0",
            name="ck_tournament_max_participants_positive",
        ),
    )
