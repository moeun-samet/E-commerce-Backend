from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime
from app.core.database import Base

class Branch(Base):
    __tablename__ = "branches"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    code = Column(String, unique=True, index=True, nullable=False)
    address = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    latitude = Column(Float, default=11.5564)
    longitude = Column(Float, default=104.9282)
    is_active = Column(Boolean, default=True)
    opening_hours = Column(String, default="07:00 AM - 10:00 PM")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
