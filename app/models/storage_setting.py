from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from app.core.database import Base


class StorageSetting(Base):
    __tablename__ = "storage_settings"

    id = Column(Integer, primary_key=True, index=True)
    storage_provider = Column(String, default="neon", nullable=False)  # "neon" | "google_sheets"
    google_sheet_url = Column(Text, nullable=True)
    google_sheet_id = Column(String, nullable=True)
    auto_sync_sheets = Column(Boolean, default=True, nullable=False)
    last_synced_at = Column(DateTime, nullable=True)
    last_sync_status = Column(String, nullable=True)
    last_sync_error = Column(Text, nullable=True)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
