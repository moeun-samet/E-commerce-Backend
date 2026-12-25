from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.cache import invalidate_catalog_cache
from app.core.database import get_db
from app.models.user import User, UserRole
from app.routers.auth import get_current_user
from app.services.google_sheets_service import (
    extract_google_sheet_id,
    get_bot_email,
    get_or_create_storage_setting,
    is_google_credentials_configured,
    pull_catalog_from_sheet,
    sync_all_data_to_sheet,
)
from app.services.telegram_security_service import (
    record_unauthorized_access,
    send_security_alert,
)

router = APIRouter(prefix="/storage-settings", tags=["Storage Settings"])


class StorageSettingsUpdateRequest(BaseModel):
    storage_provider: Literal["neon", "google_sheets"] = "neon"
    google_sheet_url: Optional[str] = None
    auto_sync_sheets: bool = True


def _serialize_setting(setting) -> dict:
    return {
        "storage_provider": setting.storage_provider,
        "google_sheet_url": setting.google_sheet_url or "",
        "google_sheet_id": setting.google_sheet_id or "",
        "auto_sync_sheets": bool(setting.auto_sync_sheets),
        "bot_email": get_bot_email(),
        "credentials_configured": is_google_credentials_configured(),
        "last_synced_at": setting.last_synced_at.isoformat() if setting.last_synced_at else None,
        "last_sync_status": setting.last_sync_status,
        "last_sync_error": setting.last_sync_error,
    }


def _require_storage_admin(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != UserRole.ADMIN.value:
        record_unauthorized_access(
            request=request,
            user=current_user,
            endpoint=request.url.path or "/storage-settings",
            alert_title="🚨 Unauthorized Storage Settings Access",
            db=db,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permission required",
        )
    return current_user


@router.get("")
def get_storage_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_storage_admin),
):
    setting = get_or_create_storage_setting(db)
    return _serialize_setting(setting)


@router.put("")
def update_storage_settings(
    payload: StorageSettingsUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_storage_admin),
):
    setting = get_or_create_storage_setting(db)

    raw_url = (payload.google_sheet_url or "").strip()
    sheet_id = extract_google_sheet_id(raw_url) if raw_url else None
    if raw_url and not sheet_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Google Sheet Link or ID.",
        )
    if payload.storage_provider == "google_sheets" and not sheet_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid Google Sheet Link or ID before switching to Google Sheets.",
        )

    setting.storage_provider = payload.storage_provider
    setting.google_sheet_url = raw_url or None
    setting.google_sheet_id = sheet_id
    setting.auto_sync_sheets = payload.auto_sync_sheets
    db.commit()
    db.refresh(setting)
    send_security_alert(
        "🗄️ Storage Database Switched",
        {
            "Active DB": setting.storage_provider,
            "Auto-Sync": str(setting.auto_sync_sheets),
            "Changed By": current_user.email,
        },
    )

    sync_counts = None
    if sheet_id and is_google_credentials_configured():
        try:
            sync_counts = sync_all_data_to_sheet(db, sheet_id)
            setting.last_synced_at = datetime.now(timezone.utc)
            setting.last_sync_status = "success"
            setting.last_sync_error = None
            db.commit()
            db.refresh(setting)
        except Exception as exc:
            db.rollback()
            setting = get_or_create_storage_setting(db)
            setting.last_sync_status = "error"
            setting.last_sync_error = str(exc)[:500]
            db.commit()
            db.refresh(setting)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Saved settings, but Google Sheet sync failed: {exc}",
            )

    response = _serialize_setting(setting)
    if sync_counts is not None:
        response["sync_counts"] = sync_counts
    return response


@router.post("/sync")
def sync_storage_now(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_storage_admin),
):
    setting = get_or_create_storage_setting(db)
    if not setting.google_sheet_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No Google Sheet is connected yet.",
        )
    if not is_google_credentials_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GOOGLE_SERVICE_ACCOUNT_JSON is not configured on the backend server.",
        )

    try:
        counts = sync_all_data_to_sheet(db, setting.google_sheet_id)
        setting.last_synced_at = datetime.now(timezone.utc)
        setting.last_sync_status = "success"
        setting.last_sync_error = None
        db.commit()
        db.refresh(setting)
        return {**_serialize_setting(setting), "sync_counts": counts}
    except Exception as exc:
        db.rollback()
        setting = get_or_create_storage_setting(db)
        setting.last_sync_status = "error"
        setting.last_sync_error = str(exc)[:500]
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to sync to Google Sheets: {exc}",
        )


@router.post("/pull")
def pull_from_google_sheet(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_storage_admin),
):
    setting = get_or_create_storage_setting(db)
    if not setting.google_sheet_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No Google Sheet is connected yet.",
        )
    if not is_google_credentials_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GOOGLE_SERVICE_ACCOUNT_JSON is not configured on the backend server.",
        )

    try:
        counts = pull_catalog_from_sheet(db, setting.google_sheet_id)
        invalidate_catalog_cache()
        setting.last_synced_at = datetime.now(timezone.utc)
        setting.last_sync_status = "success"
        setting.last_sync_error = None
        db.commit()
        db.refresh(setting)
        return {**_serialize_setting(setting), "pull_counts": counts}
    except Exception as exc:
        db.rollback()
        setting = get_or_create_storage_setting(db)
        setting.last_sync_status = "error"
        setting.last_sync_error = str(exc)[:500]
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to pull from Google Sheets: {exc}",
        )
