"""Discord community guesses for one specific bonus hunt."""
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, UniqueConstraint, Numeric
from sqlalchemy.sql import func
from backend.app.database.base import Base

class HuntPrediction(Base):
    __tablename__ = "hunt_predictions"
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey("streamers.id", ondelete="CASCADE"), nullable=False, index=True)
    hunt_id = Column(Integer, ForeignKey("bonus_hunts.id", ondelete="CASCADE"), nullable=False, index=True)
    guild_id = Column(String(32), nullable=False)
    channel_id = Column(String(32), nullable=False)
    message_id = Column(String(32))
    status = Column(String(25), nullable=False, default="publishing")
    final_balance = Column(Numeric(20, 2))
    final_highest_x = Column(Numeric(20, 4))
    published_at = Column(DateTime(timezone=True))
    closed_at = Column(DateTime(timezone=True))
    settled_at = Column(DateTime(timezone=True))
    results_announced_at = Column(DateTime(timezone=True))
    last_error = Column(String(1000))
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("hunt_id", name="uq_hunt_prediction_one_event"),)

class HuntPredictionGuess(Base):
    __tablename__ = "hunt_prediction_guesses"
    id = Column(Integer, primary_key=True)
    prediction_id = Column(Integer, ForeignKey("hunt_predictions.id", ondelete="CASCADE"), nullable=False, index=True)
    streamer_id = Column(Integer, ForeignKey("streamers.id", ondelete="CASCADE"), nullable=False, index=True)
    discord_user_id = Column(String(32), nullable=False)
    category = Column(String(16), nullable=False)
    value = Column(Numeric(20, 4), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("prediction_id", "discord_user_id", "category", name="uq_hunt_guess_category_member"),)
