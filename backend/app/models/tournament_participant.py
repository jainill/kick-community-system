
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    JSON,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class TournamentParticipant(Base):
    __tablename__ = "tournament_participants"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    tournament_id = Column(
        Integer,
        ForeignKey("tournaments.id"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )

    kick_username = Column(String(100), nullable=False)
    kick_user_id = Column(String(64), nullable=True)

    status = Column(
        String(20),
        default="registered",
        nullable=False,
    )

    placement = Column(Integer, nullable=True)
    score = Column(Integer, nullable=True)

    result_data = Column(
        JSON,
        nullable=True,
    )

    registered_at = Column(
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
            "tournament_id",
            "kick_user_id",
            name="uq_tournament_kick_participant",
        ),
    )
