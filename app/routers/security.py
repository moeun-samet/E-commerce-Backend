from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.security_setting import SecuritySetting
from app.models.user import User, UserRole
from app.routers.auth import get_current_user
from app.services.telegram_security_service import (
    _get_telegram_config,
    detect_latest_chat_id,
    get_active_block_count,
    invalidate_security_config_cache,
    send_security_alert,
    send_telegram_raw,
)

router = APIRouter(prefix="/security-settings", tags=["Security Settings"])


class SecuritySettingsUpdateRequest(BaseModel):
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    alerts_enabled: bool = True


class SecurityTestRequest(BaseModel):
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None


def _require_admin(current_user: User) -> None:
    if current_user.role != UserRole.ADMIN.value:
        send_security_alert(
            "🚨 Unauthorized Security Settings Access",
            {
                "User Email": current_user.email,
                "Role": current_user.role,
                "Endpoint": "/security-settings",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permission required",
        )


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
    return {
        "token_configured": bool(effective_token),
        "token_masked": _mask_token(effective_token),
        "telegram_chat_id": effective_chat_id,
        "alerts_enabled": bool(effective_enabled),
        "active_blocks": get_active_block_count(),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("")
def get_security_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    return _serialize_security(db)


@router.put("")
def update_security_settings(
    payload: SecuritySettingsUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
    row = _get_or_create_setting(db)

    if payload.telegram_bot_token is not None:
        cleaned_token = payload.telegram_bot_token.strip()
        if cleaned_token:
            row.telegram_bot_token = cleaned_token
    if payload.telegram_chat_id is not None:
        row.telegram_chat_id = payload.telegram_chat_id.strip() or None
    row.alerts_enabled = payload.alerts_enabled

    db.commit()
    db.refresh(row)
    invalidate_security_config_cache()
    return _serialize_security(db)


@router.post("/detect-chat-id")
def auto_detect_telegram_chat_id(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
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
    current_user: User = Depends(get_current_user),
):
    _require_admin(current_user)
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
