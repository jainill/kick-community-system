from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Index
from backend.app.database.base import Base

class CommunityRegistrationSession(Base):
    __tablename__ = 'community_registration_sessions'
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey('streamers.id', ondelete='CASCADE'), nullable=False)
    guild_id = Column(String(32), nullable=False)
    discord_id = Column(String(32), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    stage = Column(String(20), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (Index('ix_community_reg_identity', 'streamer_id', 'discord_id', 'created_at'),)

class CommunityRegistrationEvent(Base):
    __tablename__ = 'community_registration_events'
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey('streamers.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=True)
    event_type = Column(String(32), nullable=False)
    encrypted_ip = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)
