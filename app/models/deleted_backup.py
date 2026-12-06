from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Text
from app.core.database import Base


class DeletedBackup(Base):
    __tablename__ = "deleted_backups"

    id = Column(Integer, primary_key=True, index=True)
    entity_type = Column(String, index=True, nullable=False)  # product | category | branch | user
    entity_id = Column(Integer, nullable=False)
    entity_label = Column(String, nullable=False)
    payload_json = Column(Text, nullable=False)
    deleted_by = Column(String, nullable=True)
    deleted_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    restored_at = Column(DateTime, nullable=True)
