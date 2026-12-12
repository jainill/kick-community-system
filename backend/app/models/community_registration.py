from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text, Index, JSON
from backend.app.database.base import Base

class CommunityRegistrationSession(Base):
    __tablename__ = 'community_registration_sessions'
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey('streamers.id', ondelete='CASCADE'), nullable=False)
    guild_id = Column(String(32), nullable=False)
    discord_id = Column(String(32), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    stage = Column(String(20), nullable=False)
    confirmation_hash = Column(String(64), nullable=True)
    pending_kick = Column(String(100), nullable=True)
    pending_rainbet = Column(String(100), nullable=True)
    pending_ip = Column(Text, nullable=True)
    pending_network = Column(String(20), nullable=True)
    pending_browser = Column(String(64), nullable=True)
    pending_metadata = Column(JSON, nullable=True)
    pending_device = Column(String(24), nullable=True)
    pending_network_match = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (Index('ix_community_reg_identity', 'streamer_id', 'discord_id', 'created_at'), Index('ux_registration_confirmation_hash','confirmation_hash',unique=True))

class CommunityRegistrationEvent(Base):
    __tablename__ = 'community_registration_events'
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey('streamers.id', ondelete='CASCADE'), nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=True)
    event_type = Column(String(32), nullable=False)
    encrypted_ip = Column(Text, nullable=True)
    browser_match = Column(String(64), nullable=True)
    security_metadata = Column(JSON, nullable=True)
    device_category = Column(String(24), nullable=True)
    network_match = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, index=True)
    __table_args__ = (Index('ix_reg_browser_match','streamer_id','browser_match','created_at'), Index('ix_reg_network_match','streamer_id','network_match','created_at'))
