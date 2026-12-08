from sqlalchemy import Column, DateTime, String
from backend.app.database.base import Base


class OwnerAlertDispatch(Base):
    __tablename__ = 'owner_alert_dispatches'
    window_start = Column(DateTime(timezone=True), primary_key=True)
    status = Column(String(20), nullable=False)
