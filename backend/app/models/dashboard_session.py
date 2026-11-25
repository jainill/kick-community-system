
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class DashboardSession(Base):
    __tablename__ = "dashboard_sessions"

    __table_args__ = (
        UniqueConstraint(
            "session_token_hash",
            name="uq_dashboard_sessions_token_hash",
        ),
        Index(
            "ix_dashboard_sessions_expires_at",
            "expires_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    dashboard_account_id = Column(
        Integer,
        ForeignKey("dashboard_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    session_token_hash = Column(String(64), nullable=False)

    expires_at = Column(DateTime(timezone=True), nullable=False)

    revoked_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    last_seen_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )
