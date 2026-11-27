
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    JSON,
    DateTime,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class DashboardAccount(Base):
    __tablename__ = "dashboard_accounts"

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "username",
            name="uq_dashboard_accounts_streamer_username",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    username = Column(String(100), nullable=False, index=True)

    password_hash = Column(String(255), nullable=False)

    # Null means the default moderator policy; owners bypass tab restrictions.
    tab_permissions = Column(JSON, nullable=True)

    role = Column(String(20), nullable=False, default="moderator")

    is_active = Column(Boolean, nullable=False, default=True)

    created_by_dashboard_account_id = Column(
        Integer,
        ForeignKey("dashboard_accounts.id", ondelete="SET NULL"),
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
