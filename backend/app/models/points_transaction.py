
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class PointsTransaction(Base):
    __tablename__ = "points_transactions"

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

    amount = Column(Integer, nullable=False)

    transaction_type = Column(
        String(30),
        nullable=False,
    )

    description = Column(Text, nullable=True)

    reference_type = Column(String(50), nullable=True)
    reference_id = Column(String(100), nullable=True)

    idempotency_key = Column(
        String(150),
        nullable=True,
    )

    created_by_user_id = Column(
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

    __table_args__ = (
        UniqueConstraint(
            "streamer_id",
            "idempotency_key",
            name="uq_streamer_points_idempotency",
        ),
    )
