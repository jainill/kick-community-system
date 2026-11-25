
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class KickOAuthState(Base):
    __tablename__ = "kick_oauth_states"

    __table_args__ = (
        UniqueConstraint(
            "state_hash",
            name="uq_kick_oauth_states_state_hash",
        ),
        Index(
            "ix_kick_oauth_states_expires_at",
            "expires_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    state_hash = Column(String(64), nullable=False)

    code_verifier_encrypted = Column(Text, nullable=False)

    expires_at = Column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
