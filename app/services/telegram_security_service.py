import html
import ipaddress
import os
import queue
import socket
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import requests
from requests.adapters import HTTPAdapter
import urllib3.util.connection as urllib3_cn

# Prevent 3-5s Happy-Eyeballs IPv6 stalls on cloud containers / Windows networks
urllib3_cn.allowed_gai_family = lambda: socket.AF_INET

_TG_SESSION = requests.Session()
_TG_ADAPTER = HTTPAdapter(pool_connections=4, pool_maxsize=12)
_TG_SESSION.mount("https://", _TG_ADAPTER)
_TG_SESSION.mount("http://", _TG_ADAPTER)
_TG_QUEUE: "queue.Queue[Tuple[str, str, str, Dict[str, object], datetime]]" = queue.Queue(maxsize=200)
_TG_WORKER_STARTED = False

_LOCK = threading.Lock()
_FAILED_ATTEMPTS: Dict[str, List[float]] = defaultdict(list)
_BLOCKED_UNTIL: Dict[str, float] = {}
_RATE_BUCKETS: Dict[str, List[float]] = defaultdict(list)
# Maps ip -> (expires_epoch, reason)
_BANNED_IPS: Dict[str, Tuple[float, str]] = {}
_UNBANNED_CACHE_SYNCED_AT = 0.0

SCANNER_UA_SIGNATURES = (
    "dirbuster",
    "feroxbuster",
    "gobuster",
    "ffuf",
    "wfuzz",
    "sqlmap",
    "nikto",
    "nmap",
    "masscan",
    "nuclei",
    "hydra",
    "wpscan",
    "acunetix",
    "nessus",
    "openvas",
    "zgrab",
    "havij",
    "commix",
    "dirsearch",
    "burpsuite",
    "owasp",
)


_CLOUDFLARE_EDGE_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "173.245.48.0/20",
        "103.21.244.0/22",
        "103.22.200.0/22",
        "103.31.4.0/22",
        "141.101.64.0/18",
        "108.162.192.0/18",
        "190.93.240.0/20",
        "188.114.96.0/20",
        "197.234.240.0/22",
        "198.41.128.0/17",
        "162.158.0.0/15",
        "104.16.0.0/13",
        "104.24.0.0/14",
        "172.64.0.0/13",
        "131.0.72.0/22",
        "2400:cb00::/32",
        "2606:4700::/32",
        "2803:f800::/32",
        "2405:b500::/32",
        "2405:8100::/32",
        "2a06:98c0::/29",
        "2c0f:f248::/32",
    )
)


def _parse_valid_ip(raw_ip: str) -> Optional[str]:
    cleaned = (raw_ip or "").strip()
    if not cleaned:
        return None
    try:
        return str(ipaddress.ip_address(cleaned))
    except ValueError:
        return None


def _is_public_ip(raw_ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(raw_ip)
        return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved)
    except ValueError:
        return False


def _is_cloudflare_edge_ip(raw_ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(raw_ip)
        return any(addr in net for net in _CLOUDFLARE_EDGE_NETWORKS)
    except ValueError:
        return False


def _trust_cloudflare_headers() -> bool:
    raw_env = os.getenv("TRUST_CLOUDFLARE_HEADERS")
    if raw_env is not None:
        return raw_env.strip().lower() in ("1", "true", "yes", "on")
    # Render's edge runs on Cloudflare and authoritatively overwrites CF-Connecting-IP / True-Client-IP
    if bool(os.getenv("RENDER")):
        return True
    try:
        from app.core.config import settings
        return bool(getattr(settings, "TRUST_CLOUDFLARE_HEADERS", False))
    except Exception:
        return False


def extract_trusted_client_ip(request) -> str:
    """Extract real client IP without trusting spoofable X-Real-IP headers.

    On Render (whose edge runs on Cloudflare) or when TRUST_CLOUDFLARE_HEADERS=true,
    CF-Connecting-IP / True-Client-IP are overwritten by Cloudflare's edge and hold
    the true client IP. When falling back to X-Forwarded-For, skip internal and
    Cloudflare edge proxy IPs so we never mistake Render's proxy for the client.
    """
    if request is None:
        return "unknown"

    headers = getattr(request, "headers", None) or {}
    if _trust_cloudflare_headers():
        for header in ("cf-connecting-ip", "true-client-ip"):
            valid = _parse_valid_ip(headers.get(header) or "")
            if valid:
                return valid

    forwarded = (headers.get("x-forwarded-for") or "").strip()
    if forwarded:
        parts = [ip for ip in (_parse_valid_ip(p) for p in forwarded.split(",")) if ip]
        if len(parts) == 1:
            return parts[0]
        if parts:
            # Walk right-to-left skipping internal hops and Cloudflare edge proxy IPs
            for candidate in reversed(parts):
                if _is_public_ip(candidate) and not _is_cloudflare_edge_ip(candidate):
                    return candidate
            for candidate in reversed(parts):
                if _is_public_ip(candidate):
                    return candidate
            return parts[-1]

    if getattr(request, "client", None) and request.client.host:
        valid_host = _parse_valid_ip(request.client.host)
        return valid_host or request.client.host
    return "unknown"


CLI_SCRIPT_UA_SIGNATURES = (
    "curl/",
    "wget/",
    "httpie/",
    "python-requests/",
    "python-urllib/",
    "aiohttp/",
    "httpx/",
    "libwww-perl",
    "scrapy/",
)


def is_malicious_scanner_ua(user_agent: str) -> Optional[str]:
    ua_lower = (user_agent or "").lower()
    if not ua_lower:
        return None
    for sig in SCANNER_UA_SIGNATURES:
        if sig in ua_lower:
            return sig
    return None


def is_cli_script_ua(user_agent: str) -> Optional[str]:
    """Detect CLI/script HTTP clients (curl, wget, python-requests) that real mobile/web users never send."""
    ua_lower = (user_agent or "").lower()
    if not ua_lower:
        return None
    for sig in CLI_SCRIPT_UA_SIGNATURES:
        if sig in ua_lower:
            return sig
    return None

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
        if now - cached_at < 300:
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


def format_telegram_html(
    title: str,
    details: Dict[str, object],
    event_time: Optional[datetime] = None,
) -> str:
    dt = event_time.astimezone(_CAMBODIA_TZ) if event_time else datetime.now(_CAMBODIA_TZ)
    now_str = dt.strftime("%Y-%m-%d %I:%M:%S %p (ICT)")
    lines = [f"<b>{html.escape(title)}</b>"]
    for key, val in details.items():
        if val is None or val == "":
            continue
        lines.append(f"• <b>{html.escape(str(key))}:</b> <code>{html.escape(str(val))}</code>")
    lines.append(f"• <b>Time:</b> <code>{now_str}</code>")
    return "\n".join(lines)


def send_telegram_message(
    token: str,
    chat_id: str,
    title: str,
    details: Dict[str, object],
    event_time: Optional[datetime] = None,
    timeout: float = 4.0,
) -> Tuple[bool, str, Optional[int]]:
    message = format_telegram_html(title, details, event_time=event_time)
    try:
        resp = _TG_SESSION.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=timeout,
        )
        if resp.ok:
            msg_id = None
            try:
                msg_id = (resp.json().get("result") or {}).get("message_id")
            except Exception:
                pass
            return True, "Sent", msg_id
        return False, resp.text[:300], None
    except Exception as exc:
        return False, str(exc)[:300], None


def edit_telegram_message(
    token: str,
    chat_id: str,
    message_id: int,
    title: str,
    details: Dict[str, object],
    event_time: Optional[datetime] = None,
    timeout: float = 4.0,
) -> bool:
    message = format_telegram_html(title, details, event_time=event_time)
    try:
        resp = _TG_SESSION.post(
            f"https://api.telegram.org/bot{token}/editMessageText",
            json={
                "chat_id": chat_id,
                "message_id": message_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=timeout,
        )
        return resp.ok
    except Exception:
        return False


def send_telegram_raw(token: str, chat_id: str, title: str, details: Dict[str, object]) -> Tuple[bool, str]:
    ok, msg, _ = send_telegram_message(token, chat_id, title, details)
    return ok, msg


def _ensure_tg_worker() -> None:
    global _TG_WORKER_STARTED
    with _LOCK:
        if _TG_WORKER_STARTED:
            return
        _TG_WORKER_STARTED = True

    def _loop() -> None:
        while True:
            token, chat_id, title, details, event_time = _TG_QUEUE.get()
            try:
                send_telegram_message(
                    token, chat_id, title, details, event_time=event_time, timeout=6.0
                )
            except Exception:
                pass
            finally:
                _TG_QUEUE.task_done()

    threading.Thread(target=_loop, daemon=True, name="tg-alert-worker").start()


def prewarm_telegram_connection() -> None:
    """Warm config cache and TLS keep-alive connection to api.telegram.org on startup."""
    _ensure_tg_worker()

    def _warm() -> None:
        try:
            _get_telegram_config()
            _TG_SESSION.head("https://api.telegram.org", timeout=3.5)
        except Exception:
            pass

    threading.Thread(target=_warm, daemon=True, name="tg-prewarm").start()


def send_security_alert_immediate(
    title: str,
    details: Dict[str, object],
    event_time: Optional[datetime] = None,
) -> Optional[Tuple[str, str, int]]:
    """Send Telegram alert immediately using pooled HTTPS session and return (token, chat_id, message_id)."""
    token, chat_id, enabled = _get_telegram_config()
    if not enabled or not token or not chat_id:
        return None
    ok, _, msg_id = send_telegram_message(
        token, chat_id, title, details, event_time=event_time, timeout=6.0
    )
    if ok and msg_id is not None:
        return token, chat_id, int(msg_id)
    return None


def edit_security_alert(
    sent_ref: Tuple[str, str, int],
    title: str,
    details: Dict[str, object],
    event_time: Optional[datetime] = None,
) -> bool:
    token, chat_id, msg_id = sent_ref
    return edit_telegram_message(
        token, chat_id, msg_id, title, details, event_time=event_time, timeout=5.0
    )


def send_security_alert(title: str, details: Dict[str, object]) -> None:
    token, chat_id, enabled = _get_telegram_config()
    if not enabled or not token or not chat_id:
        return
    captured_at = datetime.now(_CAMBODIA_TZ)
    _ensure_tg_worker()
    try:
        _TG_QUEUE.put_nowait((token, chat_id, title, dict(details), captured_at))
    except queue.Full:
        threading.Thread(
            target=send_telegram_message,
            args=(token, chat_id, title, details, captured_at, 6.0),
            daemon=True,
        ).start()


def send_security_alert_sync(
    title: str,
    details: Dict[str, object],
    event_time: Optional[datetime] = None,
) -> None:
    """Send alert synchronously (used during server shutdown/sleep or inside worker threads)."""
    token, chat_id, enabled = _get_telegram_config()
    if not enabled or not token or not chat_id:
        return
    send_telegram_message(token, chat_id, title, details, event_time=event_time, timeout=5.0)


def detect_latest_chat_id(token: str) -> Optional[Dict[str, str]]:
    try:
        resp = _TG_SESSION.get(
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
        if len(_RATE_BUCKETS) > 5000:
            stale = [
                k for k, v in _RATE_BUCKETS.items()
                if not v or (now - v[-1]) > max(window_seconds, 900)
            ]
            for k in stale:
                _RATE_BUCKETS.pop(k, None)
        recent = [t for t in _RATE_BUCKETS[full_key] if now - t <= window_seconds]
        if len(recent) >= max_hits:
            _RATE_BUCKETS[full_key] = recent
            oldest = recent[0]
            return max(1, int(window_seconds - (now - oldest)) + 1)
        recent.append(now)
        _RATE_BUCKETS[full_key] = recent
    return None


def _sync_bans_from_db_if_needed(db) -> None:
    global _UNBANNED_CACHE_SYNCED_AT
    now = time.time()
    if db is None:
        return
    with _LOCK:
        if now - _UNBANNED_CACHE_SYNCED_AT < 60.0:
            return
        _UNBANNED_CACHE_SYNCED_AT = now
    try:
        from app.models.blocked_ip import BlockedIP

        now_dt = datetime.now(timezone.utc).replace(tzinfo=None)
        rows = db.query(BlockedIP).filter(BlockedIP.blocked_until > now_dt).all()
        with _LOCK:
            for row in rows:
                until_dt = row.blocked_until
                if until_dt.tzinfo is None:
                    until_dt = until_dt.replace(tzinfo=timezone.utc)
                _BANNED_IPS[row.ip_address] = (until_dt.timestamp(), row.reason)
    except Exception:
        pass


def is_ip_banned(ip: str, db=None) -> Optional[Tuple[str, int]]:
    """Return (reason, remaining_seconds) if IP is currently auto-banned."""
    if not ip or ip == "unknown":
        return None
    if _trust_cloudflare_headers() and _is_cloudflare_edge_ip(ip):
        return None
    _sync_bans_from_db_if_needed(db)
    now = time.time()
    with _LOCK:
        entry = _BANNED_IPS.get(ip)
        if entry:
            until, reason = entry
            if until > now:
                return reason, max(1, int(until - now))
            _BANNED_IPS.pop(ip, None)

    if db is not None:
        try:
            from app.models.blocked_ip import BlockedIP

            row = db.query(BlockedIP).filter(BlockedIP.ip_address == ip).first()
            if row and row.blocked_until:
                until_dt = row.blocked_until
                if until_dt.tzinfo is None:
                    until_dt = until_dt.replace(tzinfo=timezone.utc)
                rem = int(until_dt.timestamp() - now)
                if rem > 0:
                    with _LOCK:
                        _BANNED_IPS[ip] = (until_dt.timestamp(), row.reason)
                    return row.reason, rem
        except Exception:
            pass
    return None


def ban_attacker_ip(
    ip: str,
    reason: str,
    path: str = "",
    user_agent: str = "",
    duration_seconds: int = 86400,
    db=None,
) -> None:
    """Immediately ban an attacker/scanner IP in memory + DB and notify Telegram."""
    if not ip or ip in ("unknown", "127.0.0.1", "::1"):
        return
    if _trust_cloudflare_headers() and _is_cloudflare_edge_ip(ip):
        return
    now = time.time()
    expires_at = now + duration_seconds
    already_banned = False
    with _LOCK:
        prev = _BANNED_IPS.get(ip)
        if prev and prev[0] > now:
            already_banned = True
        _BANNED_IPS[ip] = (expires_at, reason)

    if db is not None:
        try:
            from app.models.blocked_ip import BlockedIP

            until_dt = (datetime.now(timezone.utc) + timedelta(seconds=duration_seconds)).replace(tzinfo=None)
            row = db.query(BlockedIP).filter(BlockedIP.ip_address == ip).first()
            if row:
                row.reason = reason
                row.path_probed = (path or "")[:200]
                row.user_agent = (user_agent or "")[:200]
                row.hit_count = int(row.hit_count or 0) + 1
                if until_dt > row.blocked_until:
                    row.blocked_until = until_dt
            else:
                db.add(
                    BlockedIP(
                        ip_address=ip,
                        reason=reason,
                        path_probed=(path or "")[:200],
                        user_agent=(user_agent or "")[:200],
                        hit_count=1,
                        blocked_until=until_dt,
                    )
                )
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass

    from app.services.location_service import enrich_blocked_ip_async

    enrich_blocked_ip_async(
        ip=ip,
        reason=reason,
        path=path,
        user_agent=user_agent,
        duration_seconds=duration_seconds,
        notify_telegram=not already_banned,
    )


def unban_ip(ip: Optional[str] = None, db=None) -> int:
    """Clear a specific banned IP or all banned IPs."""
    removed = 0
    with _LOCK:
        if ip is None:
            removed = len(_BANNED_IPS)
            _BANNED_IPS.clear()
        else:
            if _BANNED_IPS.pop(ip, None) is not None:
                removed += 1
            _BLOCKED_UNTIL.pop(f"ip:{ip}", None)
            _FAILED_ATTEMPTS.pop(f"ip:{ip}", None)

    if db is not None:
        try:
            from app.models.blocked_ip import BlockedIP

            if ip is None:
                db_removed = db.query(BlockedIP).delete(synchronize_session=False)
                removed = max(removed, int(db_removed or 0))
            else:
                db_removed = (
                    db.query(BlockedIP)
                    .filter(BlockedIP.ip_address == ip)
                    .delete(synchronize_session=False)
                )
                removed = max(removed, int(db_removed or 0))
            db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
    return removed


def list_banned_ips(db=None) -> List[Dict[str, object]]:
    """Return active banned IPs for Admin Security panel."""
    _sync_bans_from_db_if_needed(db)
    now_dt = datetime.now(timezone.utc).replace(tzinfo=None)
    if db is not None:
        try:
            from app.models.blocked_ip import BlockedIP

            rows = (
                db.query(BlockedIP)
                .filter(BlockedIP.blocked_until > now_dt)
                .order_by(BlockedIP.blocked_until.desc())
                .all()
            )
            return [
                {
                    "ip_address": r.ip_address,
                    "reason": r.reason,
                    "path_probed": r.path_probed,
                    "user_agent": r.user_agent,
                    "hit_count": r.hit_count,
                    "ip_location": r.ip_location,
                    "latitude": r.latitude,
                    "longitude": r.longitude,
                    "vpn_detected": bool(r.vpn_detected),
                    "isp": r.isp,
                    "maps_url": (
                        f"https://www.google.com/maps?q={r.latitude:.6f},{r.longitude:.6f}"
                        if r.latitude is not None and r.longitude is not None
                        else None
                    ),
                    "blocked_until": r.blocked_until.isoformat() if r.blocked_until else None,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]
        except Exception:
            pass

    now = time.time()
    with _LOCK:
        return [
            {
                "ip_address": k,
                "reason": reason,
                "remaining_seconds": int(until - now),
            }
            for k, (until, reason) in _BANNED_IPS.items()
            if until > now
        ]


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


def get_active_block_count(db=None) -> int:
    _sync_bans_from_db_if_needed(db)
    now = time.time()
    with _LOCK:
        login_blocks = sum(1 for until in _BLOCKED_UNTIL.values() if until > now)
        ip_bans = sum(1 for until, _ in _BANNED_IPS.values() if until > now)
        return login_blocks + ip_bans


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


def record_unauthorized_access(
    request,
    user,
    endpoint: str,
    alert_title: str,
    db=None,
) -> Dict[str, bool]:
    """Alert on unauthorized privileged access and auto-ban / revoke immediately on customer probes.

    - Customer probing any Admin/Staff/Security/Storage/Driver endpoint:
      * 1st hit: immediately revoke JWTs and ban IP for 24h.
      * 2nd hit within 15 min (even after rotating VPN IP): auto-suspend the customer account.
    - Non-customer staff (cashier/driver) hitting an Admin-only endpoint:
      * 3rd hit in 5 min: revoke JWTs and ban IP for 24h (never auto-suspends staff accounts).
    """
    client_ip = extract_trusted_client_ip(request)
    headers = getattr(request, "headers", None) or {}
    user_agent = (headers.get("user-agent") or "")[:160]
    user_id = getattr(user, "id", None)
    user_email = getattr(user, "email", "unknown")
    user_role = getattr(user, "role", "unknown")

    is_customer_probe = user_role == "customer"

    if is_customer_probe:
        ip_triggered = True
        user_triggered = True
        severe_customer_triggered = bool(
            user_id is not None
            and check_rate_limit("unauth_priv_customer_severe", str(user_id), max_hits=1, window_seconds=900)
        )
    else:
        ip_triggered = bool(
            client_ip != "unknown"
            and check_rate_limit("unauth_priv_ip", client_ip, max_hits=2, window_seconds=300)
        )
        user_triggered = bool(
            user_id is not None
            and check_rate_limit("unauth_priv_user", str(user_id), max_hits=2, window_seconds=300)
        )
        severe_customer_triggered = False

    revoked = False
    suspended = False
    banned = False

    if (ip_triggered or user_triggered or severe_customer_triggered) and db is not None and user_id is not None:
        try:
            from app.core.cache import invalidate_user_cache
            from app.models.user import User

            db_user = db.query(User).filter(User.id == user_id).first()
            if db_user is not None:
                db_user.token_version = int(db_user.token_version or 1) + 1
                revoked = True
                if severe_customer_triggered and db_user.role == "customer" and db_user.is_active:
                    db_user.is_active = False
                    suspended = True
                db.commit()
                invalidate_user_cache(user_id)
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass

    if ip_triggered or user_triggered or severe_customer_triggered:
        if client_ip not in ("unknown", "127.0.0.1", "::1"):
            ban_attacker_ip(
                client_ip,
                reason=f"Repeated unauthorized privileged access ({endpoint} by {user_email})",
                path=endpoint,
                user_agent=user_agent,
                duration_seconds=86400,
                db=db,
            )
            banned = True

    actions = ["403 Blocked"]
    if revoked:
        actions.append("JWT Revoked")
    if banned:
        actions.append("IP Banned 24h")
    if suspended:
        actions.append("Customer Account Auto-Suspended")

    send_security_alert(
        alert_title,
        {
            "User Email": user_email,
            "Role": user_role,
            "Endpoint": endpoint,
            "IP Address": client_ip if client_ip != "unknown" else None,
            "Device": user_agent[:120] or None,
            "Action": " + ".join(actions),
        },
    )

    if suspended:
        send_security_alert(
            "🔒 Attacker Customer Account Auto-Suspended",
            {
                "User Email": user_email,
                "IP Address": client_ip,
                "Endpoint": endpoint,
                "Reason": "2+ unauthorized Admin/Staff/Driver probes in 15m",
                "Action": "Account deactivated + all JWT sessions revoked",
            },
        )

    return {"revoked": revoked, "banned": banned, "suspended": suspended}

