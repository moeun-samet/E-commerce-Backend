from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from app.core.database import Base


class SecuritySetting(Base):
    __tablename__ = "security_settings"

    id = Column(Integer, primary_key=True, index=True)
    telegram_bot_token = Column(Text, nullable=True)
    telegram_chat_id = Column(String, nullable=True)
    alerts_enabled = Column(Boolean, default=True, nullable=False)
    auto_reload_deleted_data = Column(Boolean, default=False, nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
