from sqlalchemy import Column, Integer, String, DateTime
from sqlalchemy.sql import func

from backend.app.database.connection import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    # Discord identity
    discord_id = Column(String(32), unique=True, nullable=False, index=True)

    # Kick identity
    kick_username = Column(String(100), nullable=True)
    kick_user_id = Column(String(64), nullable=True)

    # Rainbet identity
    rainbet_username = Column(String(100), nullable=True)

    # Account status
    status = Column(String(20), default="approved", nullable=False)

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )