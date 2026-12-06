import html
import os
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import requests

_LOCK = threading.Lock()
_FAILED_ATTEMPTS: Dict[str, List[float]] = defaultdict(list)
_BLOCKED_UNTIL: Dict[str, float] = {}
_RATE_BUCKETS: Dict[str, List[float]] = defaultdict(list)

_CONFIG_CACHE: Dict[str, object] = {
    "token": "",
    "chat_id": "",
    "enabled": True,
    "loaded_at": 0.0,
}

WINDOW_SECONDS = 300  # 5 minutes
MAX_FAILED_ATTEMPTS = 5
BLOCK_DURATION_SECONDS = 300  # 5 minutes


def invalidate_security_config_cache() -> None:
    with _LOCK:
        _CONFIG_CACHE["loaded_at"] = 0.0


def _get_telegram_config() -> Tuple[str, str, bool]:
    env_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    env_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    now = time.time()
    with _LOCK:
        cached_at = float(_CONFIG_CACHE.get("loaded_at", 0.0))
        if now - cached_at < 30:
            db_token = str(_CONFIG_CACHE.get("token", ""))
            db_chat_id = str(_CONFIG_CACHE.get("chat_id", ""))
            db_enabled = bool(_CONFIG_CACHE.get("enabled", True))
            return (
                env_token or db_token,
                env_chat_id or db_chat_id,
                db_enabled,
            )

    db_token = ""
    db_chat_id = ""
    db_enabled = True
    try:
        from app.core.database import SessionLocal
        from app.models.security_setting import SecuritySetting

        with SessionLocal() as db:
            row = db.query(SecuritySetting).order_by(SecuritySetting.id.asc()).first()
            if row:
                db_token = (row.telegram_bot_token or "").strip()
                db_chat_id = (row.telegram_chat_id or "").strip()
                db_enabled = bool(row.alerts_enabled)
    except Exception:
        pass

    with _LOCK:
        _CONFIG_CACHE["token"] = db_token
        _CONFIG_CACHE["chat_id"] = db_chat_id
        _CONFIG_CACHE["enabled"] = db_enabled
        _CONFIG_CACHE["loaded_at"] = now

    return env_token or db_token, env_chat_id or db_chat_id, db_enabled


_CAMBODIA_TZ = timezone(timedelta(hours=7))


def send_telegram_raw(token: str, chat_id: str, title: str, details: Dict[str, object]) -> Tuple[bool, str]:
    now_str = datetime.now(_CAMBODIA_TZ).strftime("%Y-%m-%d %I:%M:%S %p (ICT)")
    lines = [f"<b>{html.escape(title)}</b>"]
    for key, val in details.items():
        if val is None or val == "":
            continue
        lines.append(f"• <b>{html.escape(str(key))}:</b> <code>{html.escape(str(val))}</code>")
    lines.append(f"• <b>Time:</b> <code>{now_str}</code>")
    message = "\n".join(lines)

    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=8,
        )
        if resp.ok:
            return True, "Sent"
        return False, resp.text[:300]
    except Exception as exc:
        return False, str(exc)[:300]


def send_security_alert(title: str, details: Dict[str, object]) -> None:
    token, chat_id, enabled = _get_telegram_config()
    if not enabled or not token or not chat_id:
        return

    def _post():
        send_telegram_raw(token, chat_id, title, details)

    threading.Thread(target=_post, daemon=True).start()


def send_security_alert_sync(title: str, details: Dict[str, object]) -> None:
    """Send alert synchronously (used during server shutdown/sleep)."""
    token, chat_id, enabled = _get_telegram_config()
    if not enabled or not token or not chat_id:
        return
    send_telegram_raw(token, chat_id, title, details)


def detect_latest_chat_id(token: str) -> Optional[Dict[str, str]]:
    try:
        resp = requests.get(
            f"https://api.telegram.org/bot{token}/getUpdates",
            params={"limit": 25},
            timeout=8,
        )
        if not resp.ok:
            return None
        payload = resp.json()
        results = payload.get("result") or []
        for item in reversed(results):
            msg = item.get("message") or item.get("edited_message") or {}
            chat = msg.get("chat") or {}
            chat_id = chat.get("id")
            if chat_id is not None:
                return {
                    "chat_id": str(chat_id),
                    "username": str(chat.get("username") or chat.get("first_name") or ""),
                }
        return None
    except Exception:
        return None


def check_rate_limit(bucket: str, key: str, max_hits: int, window_seconds: int) -> Optional[int]:
    """Generic sliding-window rate limiter; returns retry-after seconds if exceeded."""
    now = time.time()
    full_key = f"{bucket}:{key}"
    with _LOCK:
        recent = [t for t in _RATE_BUCKETS[full_key] if now - t <= window_seconds]
        if len(recent) >= max_hits:
            _RATE_BUCKETS[full_key] = recent
            oldest = recent[0]
            return max(1, int(window_seconds - (now - oldest)) + 1)
        recent.append(now)
        _RATE_BUCKETS[full_key] = recent
    return None


def check_login_blocked(ip: str, email: str, db=None) -> Optional[int]:
    """Return remaining block seconds if IP or email is currently rate-limited."""
    now = time.time()
    keys = [f"ip:{ip}", f"email:{email.lower()}"]
    with _LOCK:
        for key in keys:
            until = _BLOCKED_UNTIL.get(key, 0)
            if until > now:
                return int(until - now) + 1
            if key in _BLOCKED_UNTIL:
                del _BLOCKED_UNTIL[key]

    if db is not None:
        try:
            from datetime import timedelta
            from sqlalchemy import or_
            from app.models.activity_log import LoginActivityLog

            cutoff = datetime.now(timezone.utc) - timedelta(seconds=WINDOW_SECONDS)
            recent_logs = (
                db.query(LoginActivityLog)
                .filter(
                    LoginActivityLog.created_at >= cutoff,
                    or_(
                        LoginActivityLog.ip_address == ip,
                        LoginActivityLog.email == email.lower(),
                    ),
                )
                .order_by(LoginActivityLog.created_at.desc(), LoginActivityLog.id.desc())
                .limit(MAX_FAILED_ATTEMPTS)
                .all()
            )
            if len(recent_logs) >= MAX_FAILED_ATTEMPTS and all(
                log.status in ("failed", "blocked") for log in recent_logs
            ):
                newest_ts = recent_logs[0].created_at
                if newest_ts is not None:
                    if newest_ts.tzinfo is None:
                        newest_ts = newest_ts.replace(tzinfo=timezone.utc)
                    elapsed = (datetime.now(timezone.utc) - newest_ts).total_seconds()
                    if elapsed < BLOCK_DURATION_SECONDS:
                        return max(1, int(BLOCK_DURATION_SECONDS - elapsed) + 1)
        except Exception:
            pass
    return None


def get_active_block_count() -> int:
    now = time.time()
    with _LOCK:
        return sum(1 for until in _BLOCKED_UNTIL.values() if until > now)


def record_failed_login(
    ip: str,
    email: str,
    user_agent: Optional[str] = None,
    reason: str = "Invalid credentials",
) -> int:
    now = time.time()
    ip_key = f"ip:{ip}"
    email_key = f"email:{email.lower()}"

    with _LOCK:
        for key in (ip_key, email_key):
            recent = [t for t in _FAILED_ATTEMPTS[key] if now - t <= WINDOW_SECONDS]
            recent.append(now)
            _FAILED_ATTEMPTS[key] = recent

        count = max(len(_FAILED_ATTEMPTS[ip_key]), len(_FAILED_ATTEMPTS[email_key]))
        if count >= MAX_FAILED_ATTEMPTS:
            _BLOCKED_UNTIL[ip_key] = now + BLOCK_DURATION_SECONDS
            _BLOCKED_UNTIL[email_key] = now + BLOCK_DURATION_SECONDS

    if count >= MAX_FAILED_ATTEMPTS:
        send_security_alert(
            "🚨 BRUTE-FORCE BLOCKED (5+ Failed Logins)",
            {
                "Email": email,
                "IP Address": ip,
                "Attempts (5m)": count,
                "Action": "Blocked for 5 minutes",
                "Reason": reason,
                "Device": (user_agent or "")[:120],
            },
        )
    elif count >= 3:
        send_security_alert(
            "⚠️ Suspicious Failed Login Attempts",
            {
                "Email": email,
                "IP Address": ip,
                "Attempts (5m)": count,
                "Reason": reason,
                "Device": (user_agent or "")[:120],
            },
        )

    return count


def clear_failed_logins(ip: str, email: str) -> None:
    with _LOCK:
        _FAILED_ATTEMPTS.pop(f"ip:{ip}", None)
        _FAILED_ATTEMPTS.pop(f"email:{email.lower()}", None)
        _BLOCKED_UNTIL.pop(f"ip:{ip}", None)
        _BLOCKED_UNTIL.pop(f"email:{email.lower()}", None)
