from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.deleted_backup import DeletedBackup
from app.models.security_setting import SecuritySetting
from app.models.user import User, UserRole
from app.routers.auth import get_current_user
from app.services.backup_restore_service import (
    is_auto_reload_enabled,
    restore_all_backups,
    restore_single_backup,
)
from app.services.telegram_security_service import (
    _get_telegram_config,
    detect_latest_chat_id,
    get_active_block_count,
    invalidate_security_config_cache,
    list_banned_ips,
    record_unauthorized_access,
    send_security_alert,
    send_telegram_raw,
    unban_ip,
)

router = APIRouter(prefix="/security-settings", tags=["Security Settings"])


class SecuritySettingsUpdateRequest(BaseModel):
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    alerts_enabled: bool = True
    auto_reload_deleted_data: bool = False


class SecurityTestRequest(BaseModel):
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None


class BulkDeleteBackupsRequest(BaseModel):
    ids: list[int]


def _require_security_admin(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != UserRole.ADMIN.value:
        record_unauthorized_access(
            request=request,
            user=current_user,
            endpoint=request.url.path or "/security-settings",
            alert_title="🚨 Unauthorized Security Settings Access",
            db=db,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permission required",
        )
    return current_user


def _get_or_create_setting(db: Session) -> SecuritySetting:
    row = db.query(SecuritySetting).order_by(SecuritySetting.id.asc()).first()
    if not row:
        row = SecuritySetting(alerts_enabled=True)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _mask_token(token: str) -> str:
    if not token or len(token) < 12:
        return ""
    return f"{token[:6]}...{token[-6:]}"


def _serialize_security(db: Session) -> dict:
    row = _get_or_create_setting(db)
    effective_token, effective_chat_id, effective_enabled = _get_telegram_config()
    pending_backups = (
        db.query(DeletedBackup).filter(DeletedBackup.restored_at.is_(None)).count()
    )
    return {
        "token_configured": bool(effective_token),
        "token_masked": _mask_token(effective_token),
        "telegram_chat_id": effective_chat_id,
        "alerts_enabled": bool(effective_enabled),
        "auto_reload_deleted_data": bool(row.auto_reload_deleted_data),
        "pending_backups": pending_backups,
        "active_blocks": get_active_block_count(db),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("")
def get_security_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    return _serialize_security(db)


@router.put("")
def update_security_settings(
    payload: SecuritySettingsUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    row = _get_or_create_setting(db)
    prev_auto_reload = bool(row.auto_reload_deleted_data)
    prev_alerts = bool(row.alerts_enabled)

    if payload.telegram_bot_token is not None:
        cleaned_token = payload.telegram_bot_token.strip()
        if cleaned_token:
            row.telegram_bot_token = cleaned_token
    if payload.telegram_chat_id is not None:
        row.telegram_chat_id = payload.telegram_chat_id.strip() or None
    row.alerts_enabled = payload.alerts_enabled
    row.auto_reload_deleted_data = payload.auto_reload_deleted_data

    db.commit()
    db.refresh(row)

    # Emit critical tamper alert BEFORE invalidating cache if alerts or anti-delete guard were turned off
    if prev_alerts and not bool(row.alerts_enabled):
        token, chat_id, _ = _get_telegram_config()
        if token and chat_id:
            send_telegram_raw(
                token,
                chat_id,
                "⚠️ CRITICAL: Telegram Security Alerts Disabled!",
                {
                    "Changed By": current_user.email,
                    "Auto-Reload Guard": "ON" if row.auto_reload_deleted_data else "OFF",
                },
            )
    elif prev_auto_reload and not bool(row.auto_reload_deleted_data):
        send_security_alert(
            "⚠️ CRITICAL: Anti-Delete Guard Disabled!",
            {
                "Changed By": current_user.email,
                "Status": "auto_reload_deleted_data switched to OFF",
            },
        )

    invalidate_security_config_cache()
    return _serialize_security(db)


@router.post("/detect-chat-id")
def auto_detect_telegram_chat_id(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    token, _, _ = _get_telegram_config()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please save your Telegram Bot Token first.",
        )

    detected = detect_latest_chat_id(token)
    if not detected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No recent message found. Open your Telegram bot and press /start or send 'hi', then click Auto-Detect again.",
        )

    row = _get_or_create_setting(db)
    row.telegram_chat_id = detected["chat_id"]
    db.commit()
    invalidate_security_config_cache()

    send_telegram_raw(
        token,
        detected["chat_id"],
        "🛡️ Telegram Security Bot Connected!",
        {
            "Connected By": current_user.email,
            "Telegram User": detected.get("username") or detected["chat_id"],
            "Protection": "Brute-Force + Admin Login + Honeypot Scanner + Audit Alerts",
        },
    )
    return {
        **_serialize_security(db),
        "detected": detected,
    }


@router.post("/test")
def test_telegram_alert(
    payload: SecurityTestRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    if payload:
        row = _get_or_create_setting(db)
        changed = False
        if payload.telegram_bot_token and payload.telegram_bot_token.strip():
            row.telegram_bot_token = payload.telegram_bot_token.strip()
            changed = True
        if payload.telegram_chat_id and payload.telegram_chat_id.strip():
            row.telegram_chat_id = payload.telegram_chat_id.strip()
            changed = True
        if changed:
            db.commit()
            invalidate_security_config_cache()

    token, chat_id, _ = _get_telegram_config()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Telegram Bot Token is not configured yet.",
        )
    if not chat_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Telegram Chat ID is not configured yet. Send /start to your bot and click Auto-Detect.",
        )

    ok, detail = send_telegram_raw(
        token,
        chat_id,
        "🛡️ Test Security Alert (Multi Shop POS)",
        {
            "Triggered By": current_user.email,
            "Status": "All anti-hack & intrusion alerts are active!",
        },
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Telegram API error: {detail}",
        )
    return {
        **_serialize_security(db),
        "message": "Test alert sent to Telegram!",
        "detail": detail,
    }


def _serialize_backup(b: DeletedBackup) -> dict:
    return {
        "id": b.id,
        "entity_type": b.entity_type,
        "entity_id": b.entity_id,
        "entity_label": b.entity_label,
        "deleted_by": b.deleted_by,
        "deleted_at": b.deleted_at.isoformat() if b.deleted_at else None,
        "restored_at": b.restored_at.isoformat() if b.restored_at else None,
    }


@router.get("/backups")
def list_deleted_backups(
    limit: int = 100,
    page: int | None = None,
    page_size: int = 10,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    query = db.query(DeletedBackup).order_by(
        DeletedBackup.deleted_at.desc(), DeletedBackup.id.desc()
    )
    if page is None:
        safe_limit = max(1, min(limit, 300))
        rows = query.limit(safe_limit).all()
        return [_serialize_backup(b) for b in rows]

    safe_page_size = max(1, min(page_size, 100))
    total = db.query(DeletedBackup).count()
    total_pages = max(1, (total + safe_page_size - 1) // safe_page_size)
    safe_page = max(1, min(page, total_pages))
    offset = (safe_page - 1) * safe_page_size
    rows = query.offset(offset).limit(safe_page_size).all()
    return {
        "items": [_serialize_backup(b) for b in rows],
        "total": total,
        "page": safe_page,
        "page_size": safe_page_size,
        "total_pages": total_pages,
    }


@router.post("/backups/restore-all")
def restore_all_deleted_backups(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    count = restore_all_backups(db, current_user.email)
    return {
        **_serialize_security(db),
        "restored_count": count,
        "message": f"Reloaded {count} deleted records back into the database!",
    }


def _ensure_auto_reload_disabled_for_vault_delete(
    db: Session,
    current_user: User,
    action_label: str,
) -> None:
    if is_auto_reload_enabled(db):
        send_security_alert(
            "🛡️ ANTI-DELETE GUARD: Blocked Vault Deletion!",
            {
                "Action": action_label,
                "Triggered By": current_user.email,
                "Status": "Blocked because Auto-Reload Guard is ON",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Auto-Reload Guard is ON. Turn OFF Auto-Reload Deleted Data before deleting backup records.",
        )


@router.post("/backups/delete-selected")
def delete_selected_backups(
    payload: BulkDeleteBackupsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    _ensure_auto_reload_disabled_for_vault_delete(
        db, current_user, "Delete Selected Vault Backups"
    )
    unique_ids = list(
        dict.fromkeys(i for i in payload.ids if isinstance(i, int) and i > 0)
    )
    if not unique_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please select at least one backup record to delete.",
        )
    if len(unique_ids) > 300:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You can delete at most 300 backup records at a time.",
        )

    deleted_count = (
        db.query(DeletedBackup)
        .filter(DeletedBackup.id.in_(unique_ids))
        .delete(synchronize_session=False)
    )
    db.commit()

    if deleted_count > 0:
        send_security_alert(
            "🗑️ Selected Recovery Backups Deleted",
            {
                "Deleted By": current_user.email,
                "Deleted Count": str(deleted_count),
                "Requested IDs": str(len(unique_ids)),
            },
        )

    return {
        **_serialize_security(db),
        "deleted_count": deleted_count,
        "message": f"Permanently deleted {deleted_count} selected backup record(s).",
    }


def _clear_all_backups_impl(db: Session, current_user: User) -> dict:
    _ensure_auto_reload_disabled_for_vault_delete(
        db, current_user, "Clear All Vault Backups"
    )
    deleted_count = db.query(DeletedBackup).delete(synchronize_session=False)
    db.commit()

    if deleted_count > 0:
        send_security_alert(
            "🗑️ Data Recovery Vault Cleared",
            {
                "Cleared By": current_user.email,
                "Deleted Count": str(deleted_count),
            },
        )

    return {
        **_serialize_security(db),
        "deleted_count": deleted_count,
        "message": f"Cleared {deleted_count} backup record(s) from Data Recovery Vault.",
    }


@router.post("/backups/clear")
def clear_all_deleted_backups_post(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    return _clear_all_backups_impl(db, current_user)


@router.delete("/backups")
def clear_all_deleted_backups_delete(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    return _clear_all_backups_impl(db, current_user)


@router.post("/backups/{backup_id}/restore")
def restore_deleted_backup_item(
    backup_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    try:
        backup = restore_single_backup(db, backup_id, current_user.email)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return {
        **_serialize_security(db),
        "restored_item": {
            "id": backup.id,
            "entity_type": backup.entity_type,
            "entity_label": backup.entity_label,
            "restored_at": backup.restored_at.isoformat() if backup.restored_at else None,
        },
    }


@router.delete("/backups/{backup_id}")
def delete_single_backup(
    backup_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    _ensure_auto_reload_disabled_for_vault_delete(
        db, current_user, f"Delete Vault Backup #{backup_id}"
    )
    backup = db.query(DeletedBackup).filter(DeletedBackup.id == backup_id).first()
    if not backup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Backup record not found",
        )

    label = backup.entity_label or f"{backup.entity_type} #{backup.entity_id}"
    entity_type = backup.entity_type
    db.delete(backup)
    db.commit()

    send_security_alert(
        "🗑️ Recovery Backup Deleted",
        {
            "Deleted By": current_user.email,
            "Type": entity_type,
            "Item": label,
            "Backup ID": str(backup_id),
        },
    )

    return {
        **_serialize_security(db),
        "deleted_count": 1,
        "deleted_id": backup_id,
        "message": f"Permanently deleted backup '{label}'.",
    }


@router.get("/blocked-ips")
def get_blocked_ips_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    return list_banned_ips(db=db)


@router.delete("/blocked-ips/{ip_address}")
def unban_single_ip(
    ip_address: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    removed = unban_ip(ip_address.strip(), db=db)
    return {"message": f"Unbanned {ip_address}", "removed": removed}


@router.post("/blocked-ips/clear")
def clear_all_banned_ips(
    db: Session = Depends(get_db),
    current_user: User = Depends(_require_security_admin),
):
    removed = unban_ip(None, db=db)
    return {"message": "Cleared all banned IPs", "removed": removed}
