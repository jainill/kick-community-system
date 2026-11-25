"""Platform-wide Kick chat identity and short-lived OAuth handshakes."""
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean
from sqlalchemy.sql import func
from backend.app.database.base import Base


class PlatformKickBot(Base):
    __tablename__ = "platform_kick_bots"

    id = Column(Integer, primary_key=True)
    kick_user_id = Column(String(64), nullable=True)
    kick_username = Column(String(100), nullable=True)
    access_token_encrypted = Column(Text, nullable=True)
    refresh_token_encrypted = Column(Text, nullable=True)
    token_expires_at = Column(DateTime(timezone=True), nullable=True)
    scopes = Column(Text, nullable=True)
    is_connected = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class PlatformKickBotOAuthState(Base):
    __tablename__ = "platform_kick_bot_oauth_states"

    id = Column(Integer, primary_key=True)
    state_hash = Column(String(64), nullable=False, unique=True)
    platform_account_id = Column(Integer, nullable=False)
    verifier_encrypted = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
