from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, Index
from backend.app.database.base import Base


class OwnerSecurityEvent(Base):
    """Restricted login events; no viewer data or attempted passwords."""
    __tablename__ = "owner_security_events"
    id = Column(Integer, primary_key=True)
    scope = Column(String(20), nullable=False)
    streamer_id = Column(Integer, nullable=True)
    account_id = Column(Integer, nullable=True)
    successful = Column(Boolean, nullable=False)
    encrypted_ip = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (Index("ix_owner_security_events_created_at", "created_at"),)
