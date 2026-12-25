import atexit
from contextlib import asynccontextmanager
import os
import threading
from urllib.parse import unquote
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from app.core.config import settings
from app.core.database import engine, Base, SessionLocal
from app.routers import (
    auth_router,
    products_router,
    orders_router,
    uploads_router,
    categories_router,
    branches_router,
    discount_cards_router,
    storage_router,
    security_router
)
from app.core.cache import cache_set_json_bytes, invalidate_user_cache
from app.core.security import decode_access_token
from app.models.user import User
from app.routers.products import build_bootstrap_payload
from app.services.location_service import notify_wake_opener_async, sanitize_coordinates
from app.services.seed_data import migrate_and_seed
from app.services.telegram_security_service import (
    ban_attacker_ip,
    check_rate_limit,
    extract_trusted_client_ip,
    is_cli_script_ua,
    is_ip_banned,
    is_malicious_scanner_ua,
    needs_ban_cache_sync,
    prewarm_telegram_connection,
    send_security_alert,
    send_security_alert_sync,
)

# Create missing tables before serving requests.
Base.metadata.create_all(bind=engine)

with engine.begin() as conn:
    user_cols = {col["name"] for col in inspect(conn).get_columns("users")}
    if "permissions" not in user_cols:
        conn.execute(text("ALTER TABLE users ADD COLUMN permissions TEXT"))
    if "token_version" not in user_cols:
        conn.execute(text("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1"))
    sec_cols = {col["name"] for col in inspect(conn).get_columns("security_settings")}
    if "auto_reload_deleted_data" not in sec_cols:
        conn.execute(
            text(
                "ALTER TABLE security_settings ADD COLUMN auto_reload_deleted_data BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
    log_cols = {col["name"] for col in inspect(conn).get_columns("login_activity_logs")}
    for col_sql in (
        ("latitude", "ALTER TABLE login_activity_logs ADD COLUMN latitude DOUBLE PRECISION"),
        ("longitude", "ALTER TABLE login_activity_logs ADD COLUMN longitude DOUBLE PRECISION"),
        ("location_accuracy_m", "ALTER TABLE login_activity_logs ADD COLUMN location_accuracy_m DOUBLE PRECISION"),
        ("location_label", "ALTER TABLE login_activity_logs ADD COLUMN location_label VARCHAR"),
        ("location_source", "ALTER TABLE login_activity_logs ADD COLUMN location_source VARCHAR"),
        ("ip_location", "ALTER TABLE login_activity_logs ADD COLUMN ip_location VARCHAR"),
        ("vpn_detected", "ALTER TABLE login_activity_logs ADD COLUMN vpn_detected BOOLEAN NOT NULL DEFAULT FALSE"),
        ("device_timezone", "ALTER TABLE login_activity_logs ADD COLUMN device_timezone VARCHAR"),
    ):
        if col_sql[0] not in log_cols:
            conn.execute(text(col_sql[1]))
    blocked_cols = {col["name"] for col in inspect(conn).get_columns("blocked_ips")}
    for col_sql in (
        ("ip_location", "ALTER TABLE blocked_ips ADD COLUMN ip_location VARCHAR"),
        ("latitude", "ALTER TABLE blocked_ips ADD COLUMN latitude DOUBLE PRECISION"),
        ("longitude", "ALTER TABLE blocked_ips ADD COLUMN longitude DOUBLE PRECISION"),
        ("vpn_detected", "ALTER TABLE blocked_ips ADD COLUMN vpn_detected BOOLEAN NOT NULL DEFAULT FALSE"),
        ("isp", "ALTER TABLE blocked_ips ADD COLUMN isp VARCHAR"),
    ):
        if col_sql[0] not in blocked_cols:
            conn.execute(text(col_sql[1]))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_user_created ON orders (user_id, created_at DESC)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_created_at ON orders (created_at DESC)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_status ON orders (status)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_driver_status ON orders (driver_user_id, status)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_order_items_order_id ON order_items (order_id)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_products_is_featured ON products (is_featured)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_discount_cards_user_used ON discount_cards (user_id, is_used)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_login_logs_created_at ON login_activity_logs (created_at DESC)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_login_logs_email_created ON login_activity_logs (email, created_at DESC)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_login_logs_ip_created ON login_activity_logs (ip_address, created_at DESC)"))

with SessionLocal() as db:
    migrate_and_seed(db)

_shutdown_lock = threading.Lock()
_shutdown_notified = False
_wake_opener_lock = threading.Lock()
_awaiting_wake_opener = True


def _prewarm_runtime_caches_async() -> None:
    """Warm ban cache + catalog bootstrap bytes in background on startup."""
    def _warm() -> None:
        try:
            with SessionLocal() as warm_db:
                is_ip_banned("0.0.0.0", db=warm_db)
                payload = build_bootstrap_payload(warm_db)
                cache_set_json_bytes("catalog:bootstrap:v1", payload, ttl_seconds=60.0)
        except Exception:
            pass

    threading.Thread(target=_warm, daemon=True, name="runtime-cache-prewarm").start()


def _notify_server_shutdown_once(reason: str = "Render spin-down or restart") -> None:
    global _shutdown_notified
    with _shutdown_lock:
        if _shutdown_notified:
            return
        _shutdown_notified = True
    send_security_alert_sync(
        "🔴 Server Closed / Shutdown",
        {
            "Service": settings.PROJECT_NAME,
            "Environment": settings.ENVIRONMENT,
            "Status": reason,
        },
    )


atexit.register(_notify_server_shutdown_once, "Process exit / server stopped")


@asynccontextmanager
async def lifespan(app_instance: FastAPI):
    global _shutdown_notified, _awaiting_wake_opener
    with _shutdown_lock:
        _shutdown_notified = False
    with _wake_opener_lock:
        _awaiting_wake_opener = True
    prewarm_telegram_connection()
    _prewarm_runtime_caches_async()
    send_security_alert(
        "🟢 Server Woke Up / Online",
        {
            "Service": settings.PROJECT_NAME,
            "Environment": settings.ENVIRONMENT,
            "Status": "Ready to handle requests (tracking who opened...)",
        },
    )
    try:
        yield
    finally:
        _notify_server_shutdown_once("Render spin-down or graceful shutdown")


_is_production = settings.ENVIRONMENT.strip().lower() == "production"
_hide_public_docs = _is_production or bool(os.getenv("RENDER"))

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Omni POS and delivery API with authenticated real-time order events.",
    docs_url=None if _hide_public_docs else "/docs",
    redoc_url=None if _hide_public_docs else "/redoc",
    openapi_url=None if _hide_public_docs else "/openapi.json",
    lifespan=lifespan,
)

_HONEYPOT_PATHS = (
    "/.env",
    "/.env.local",
    "/.env.production",
    "/.env.bak",
    "/.git",
    "/.aws",
    "/.ssh",
    "/id_rsa",
    "/wp-admin",
    "/wp-login",
    "/wp-content",
    "/wp-config",
    "/phpmyadmin",
    "/pma",
    "/config.php",
    "/config.json",
    "/config.yml",
    "/docker-compose.yml",
    "/backup.sql",
    "/dump.sql",
    "/database.sql",
    "/xmlrpc.php",
    "/admin.php",
    "/shell.php",
    "/vendor/phpunit",
    "/actuator",
    "/cgi-bin",
    "/etc/passwd",
    "/server-status",
    "/.well-known/security",
    "/.htaccess",
    "/.htpasswd",
    "/debug/default",
    "/console",
    "/solr/",
    "/telescope",
    "/graphql",
)

_EXPLOIT_SIGNATURES = (
    "../",
    "..\\",
    "<script",
    "union select",
    "union+select",
    "etc/passwd",
    "eval(",
    "base64_decode",
    "${jndi:",
)

_BENIGN_BROWSER_404_PATHS = (
    "/favicon.ico",
    "/robots.txt",
    "/sitemap.xml",
    "/manifest.json",
    "/browserconfig.xml",
    "/.well-known/apple-app-site-association",
    "/.well-known/assetlinks.json",
)


def _apply_security_headers(response, path_lower: str = ""):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(self), camera=(), microphone=()"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if "/auth/" in path_lower or "/security-settings" in path_lower:
        response.headers["Cache-Control"] = "no-store"
    return response


def _has_admin_recovery_token(request: Request, db) -> bool:
    auth_header = request.headers.get("authorization") or ""
    if not auth_header.lower().startswith("bearer "):
        return False
    token = auth_header[7:].strip()
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        return False
    try:
        uid = int(payload["sub"])
    except (TypeError, ValueError):
        return False
    from app.models.user import User, UserRole

    u = db.query(User).filter(User.id == uid).first()
    if not u or not u.is_active or u.role != UserRole.ADMIN.value:
        return False
    raw_tv = payload.get("tv", 1)
    token_tv = 1 if raw_tv is None else int(raw_tv)
    return token_tv == int(u.token_version or 1)


@app.middleware("http")
async def security_guard_middleware(request: Request, call_next):
    global _awaiting_wake_opener
    path_lower = unquote(request.url.path or "").lower()
    query_lower = unquote(request.url.query or "").lower()
    user_agent = (request.headers.get("user-agent") or "")[:160]
    client_ip = extract_trusted_client_ip(request)

    if request.method.upper() in ("TRACE", "TRACK"):
        return _apply_security_headers(
            JSONResponse(status_code=405, content={"detail": "Method not allowed"}),
            path_lower,
        )

    # Identify who triggered the first non-preflight user/API request after Server Woke Up
    if request.method.upper() != "OPTIONS" and not user_agent.lower().startswith(("render/", "go-http-client")):
        should_report_opener = False
        if _awaiting_wake_opener:
            with _wake_opener_lock:
                if _awaiting_wake_opener:
                    _awaiting_wake_opener = False
                    should_report_opener = True
        if should_report_opener:
            opener_label = "Visitor / Not Logged In Yet"
            auth_hdr = request.headers.get("authorization") or ""
            if auth_hdr.lower().startswith("bearer "):
                payload = decode_access_token(auth_hdr[7:].strip())
                if payload and payload.get("sub"):
                    try:
                        with SessionLocal() as wake_db:
                            u = wake_db.query(User).filter(User.id == int(payload["sub"])).first()
                            if u:
                                opener_label = f"{u.full_name or u.email} ({u.email}) [{u.role}]"
                    except Exception:
                        pass
            h_lat, h_lng, h_acc = sanitize_coordinates(
                request.headers.get("x-device-lat"),
                request.headers.get("x-device-lng"),
                request.headers.get("x-device-acc"),
            )
            h_offset = None
            raw_off = request.headers.get("x-device-offset")
            if raw_off is not None:
                try:
                    h_offset = int(raw_off)
                except (TypeError, ValueError):
                    h_offset = None
            notify_wake_opener_async(
                ip=client_ip,
                method=request.method.upper(),
                path=request.url.path,
                source=(request.headers.get("origin") or request.headers.get("referer") or "Mobile App / Direct")[:120],
                user_agent=user_agent,
                opener_label=opener_label,
                lat=h_lat,
                lng=h_lng,
                accuracy_m=h_acc,
                device_timezone=request.headers.get("x-device-tz"),
                device_utc_offset_mins=h_offset,
            )

    is_unban_route = path_lower.startswith(f"{settings.API_V1_STR.lower()}/security-settings/blocked-ips")
    bypass_for_admin_recovery = False
    if is_unban_route:
        with SessionLocal() as rec_db:
            bypass_for_admin_recovery = _has_admin_recovery_token(request, rec_db)

    if not bypass_for_admin_recovery:
        if needs_ban_cache_sync():
            with SessionLocal() as sync_db:
                ban_info = is_ip_banned(client_ip, db=sync_db)
        else:
            ban_info = is_ip_banned(client_ip)
        if ban_info:
            reason, rem_secs = ban_info
            return _apply_security_headers(
                JSONResponse(
                    status_code=403,
                    content={
                        "detail": f"Access denied: your IP is blocked ({reason}). Retry in {rem_secs}s.",
                    },
                ),
                path_lower,
            )

        scanner_sig = is_malicious_scanner_ua(user_agent)
        if scanner_sig:
            with SessionLocal() as sec_db:
                ban_attacker_ip(
                    client_ip,
                    reason=f"Automated exploit scanner ({scanner_sig})",
                    path=request.url.path,
                    user_agent=user_agent,
                    duration_seconds=86400,
                    db=sec_db,
                )
            return _apply_security_headers(
                JSONResponse(status_code=403, content={"detail": "Access denied"}),
                path_lower,
            )

        if _hide_public_docs:
            cli_sig = is_cli_script_ua(user_agent)
            if cli_sig:
                api_prefix = settings.API_V1_STR.lower()
                cli_ban_prefixes = (
                    f"{api_prefix}/security-settings",
                    f"{api_prefix}/storage-settings",
                    f"{api_prefix}/auth/",
                    f"{api_prefix}/orders",
                    f"{api_prefix}/uploads",
                )
                if path_lower.startswith(cli_ban_prefixes):
                    with SessionLocal() as sec_db:
                        ban_attacker_ip(
                            client_ip,
                            reason=f"CLI script probing restricted endpoint ({cli_sig})",
                            path=request.url.path,
                            user_agent=user_agent,
                            duration_seconds=86400,
                            db=sec_db,
                        )
                    return _apply_security_headers(
                        JSONResponse(status_code=403, content={"detail": "Access denied"}),
                        path_lower,
                    )

        is_honeypot = any(hp in path_lower for hp in _HONEYPOT_PATHS)
        is_exploit_payload = any(
            sig in path_lower or sig in query_lower for sig in _EXPLOIT_SIGNATURES
        )
        if is_honeypot or is_exploit_payload:
            with SessionLocal() as sec_db:
                ban_attacker_ip(
                    client_ip,
                    reason="Honeypot or exploit payload probe",
                    path=request.url.path,
                    user_agent=user_agent,
                    duration_seconds=86400,
                    db=sec_db,
                )
            return _apply_security_headers(
                JSONResponse(status_code=403, content={"detail": "Access denied"}),
                path_lower,
            )

        # Mass-Delete Guard: 6+ DELETE calls on core entities within 60s revokes session & blocks IP
        if request.method.upper() == "DELETE" and any(
            path_lower.startswith(f"{settings.API_V1_STR.lower()}{prefix}")
            for prefix in ("/products/", "/categories/", "/branches/", "/auth/users/")
        ):
            auth_header = request.headers.get("authorization") or ""
            caller_uid = None
            if auth_header.lower().startswith("bearer "):
                payload = decode_access_token(auth_header[7:].strip())
                if payload and payload.get("sub"):
                    try:
                        caller_uid = int(payload["sub"])
                    except (TypeError, ValueError):
                        caller_uid = None
            burst_key = f"user:{caller_uid}" if caller_uid else f"ip:{client_ip}"
            if check_rate_limit("mass_delete", burst_key, max_hits=5, window_seconds=60):
                revoked_email = "unauthenticated"
                with SessionLocal() as sec_db:
                    if caller_uid:
                        compromised = sec_db.query(User).filter(User.id == caller_uid).first()
                        if compromised:
                            compromised.token_version = int(compromised.token_version or 1) + 1
                            revoked_email = compromised.email
                            sec_db.commit()
                            invalidate_user_cache(caller_uid)
                    ban_attacker_ip(
                        client_ip,
                        reason=f"Mass-Delete Guard triggered (6+ DELETE/min by {revoked_email})",
                        path=request.url.path,
                        user_agent=user_agent,
                        duration_seconds=3600,
                        db=sec_db,
                    )
                return _apply_security_headers(
                    JSONResponse(
                        status_code=403,
                        content={"detail": "Mass-Delete Guard triggered: session revoked and IP blocked."},
                    ),
                    path_lower,
                )

    flood_retry = check_rate_limit("global_ip", client_ip, max_hits=180, window_seconds=60)
    if flood_retry:
        # Escalate to 1h ban on extreme flood (300+ req/min)
        if check_rate_limit("global_ip_severe", client_ip, max_hits=300, window_seconds=60):
            with SessionLocal() as sec_db:
                ban_attacker_ip(
                    client_ip,
                    reason="Severe HTTP flood / DoS attempt",
                    path=request.url.path,
                    user_agent=user_agent,
                    duration_seconds=3600,
                    db=sec_db,
                )
        return _apply_security_headers(
            JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded. Slow down ({flood_retry}s)."},
            ),
            path_lower,
        )

    response = await call_next(request)

    if response.status_code == 404:
        matched_route = request.scope.get("route")
        is_benign_404 = (
            path_lower in _BENIGN_BROWSER_404_PATHS
            or path_lower.startswith("/apple-touch-icon")
        )
        is_render_health = user_agent.lower().startswith("render/")
        if (
            matched_route is None
            and _hide_public_docs
            and request.method.upper() != "OPTIONS"
            and not is_benign_404
            and not is_render_health
        ):
            with SessionLocal() as sec_db:
                if not _has_admin_recovery_token(request, sec_db):
                    ban_attacker_ip(
                        client_ip,
                        reason=f"Endpoint scan on unknown path ({request.method.upper()} {request.url.path})",
                        path=request.url.path,
                        user_agent=user_agent,
                        duration_seconds=86400,
                        db=sec_db,
                    )
                    return _apply_security_headers(
                        JSONResponse(status_code=403, content={"detail": "Access denied"}),
                        path_lower,
                    )
        elif path_lower.startswith("/api/"):
            if check_rate_limit("404_probe", client_ip, max_hits=12, window_seconds=60):
                with SessionLocal() as sec_db:
                    ban_attacker_ip(
                        client_ip,
                        reason="Directory brute-force (12+ 404 probes/min)",
                        path=request.url.path,
                        user_agent=user_agent,
                        duration_seconds=86400,
                        db=sec_db,
                    )
                return _apply_security_headers(
                    JSONResponse(status_code=403, content={"detail": "Access denied"}),
                    path_lower,
                )

    if (
        response.status_code == 405
        and _hide_public_docs
        and path_lower.startswith("/api/")
        and request.method.upper() not in ("OPTIONS", "HEAD")
        and not user_agent.lower().startswith("render/")
    ):
        with SessionLocal() as sec_db:
            if not _has_admin_recovery_token(request, sec_db):
                ban_attacker_ip(
                    client_ip,
                    reason=f"Method scan on API endpoint ({request.method.upper()} {request.url.path})",
                    path=request.url.path,
                    user_agent=user_agent,
                    duration_seconds=86400,
                    db=sec_db,
                )
                return _apply_security_headers(
                    JSONResponse(status_code=403, content={"detail": "Access denied"}),
                    path_lower,
                )

    if response.status_code == 403 and path_lower.startswith("/api/"):
        if check_rate_limit("403_probe", client_ip, max_hits=5, window_seconds=300):
            with SessionLocal() as sec_db:
                ban_attacker_ip(
                    client_ip,
                    reason="Repeated 403 Forbidden probing (6+ hits/5m)",
                    path=request.url.path,
                    user_agent=user_agent,
                    duration_seconds=86400,
                    db=sec_db,
                )
            return _apply_security_headers(
                JSONResponse(status_code=403, content={"detail": "Access denied"}),
                path_lower,
            )

    return _apply_security_headers(response, path_lower)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    send_security_alert(
        "💥 Unhandled Server Error (500)",
        {
            "Path": request.url.path,
            "Method": request.method,
            "Error": f"{type(exc).__name__}: {str(exc)[:200]}",
        },
    )
    return _apply_security_headers(
        JSONResponse(status_code=500, content={"detail": "Internal server error"})
    )


app.add_middleware(GZipMiddleware, minimum_size=500)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(
        {
            *(
                origin.strip()
                for origin in settings.CORS_ORIGINS.split(",")
                if origin.strip()
            ),
            "https://e-commerce-frontend-nine-lime.vercel.app",
            "https://multilshop.vercel.app",
        }
    ),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(products_router, prefix=settings.API_V1_STR)
app.include_router(orders_router, prefix=settings.API_V1_STR)
app.include_router(uploads_router, prefix=settings.API_V1_STR)
app.include_router(categories_router, prefix=settings.API_V1_STR)
app.include_router(branches_router, prefix=settings.API_V1_STR)
app.include_router(discount_cards_router, prefix=settings.API_V1_STR)
app.include_router(storage_router, prefix=settings.API_V1_STR)
app.include_router(security_router, prefix=settings.API_V1_STR)

@app.get("/")
def root():
    return {
        "project": "Omni Delivery & POS Ecosystem API",
        "database": "PostgreSQL",
        "cloud_storage": "Cloudinary" if settings.CLOUDINARY_CLOUD_NAME else "Not configured",
        "auth": "Google OAuth 2.0 & Admin JWT",
        "docs": None if _hide_public_docs else "/docs",
        "status": "Online"
    }
