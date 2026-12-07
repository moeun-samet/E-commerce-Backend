import atexit
from contextlib import asynccontextmanager
import threading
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
from app.services.seed_data import migrate_and_seed
from app.services.telegram_security_service import (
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
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_user_created ON orders (user_id, created_at DESC)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_orders_status ON orders (status)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_order_items_order_id ON order_items (order_id)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_products_is_featured ON products (is_featured)"))

with SessionLocal() as db:
    migrate_and_seed(db)

_shutdown_lock = threading.Lock()
_shutdown_notified = False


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
    global _shutdown_notified
    with _shutdown_lock:
        _shutdown_notified = False
    send_security_alert(
        "🟢 Server Woke Up / Online",
        {
            "Service": settings.PROJECT_NAME,
            "Environment": settings.ENVIRONMENT,
            "Status": "Ready to handle requests",
        },
    )
    try:
        yield
    finally:
        _notify_server_shutdown_once("Render spin-down or graceful shutdown")


_is_production = settings.ENVIRONMENT.strip().lower() == "production"

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Omni POS and delivery API with authenticated real-time order events.",
    docs_url=None if _is_production else "/docs",
    redoc_url=None if _is_production else "/redoc",
    openapi_url=None if _is_production else "/openapi.json",
    lifespan=lifespan,
)

_HONEYPOT_PATHS = (
    "/.env",
    "/.git",
    "/wp-admin",
    "/wp-login.php",
    "/phpmyadmin",
    "/config.php",
    "/xmlrpc.php",
    "/admin.php",
    "/shell.php",
)


def _apply_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.middleware("http")
async def security_guard_middleware(request: Request, call_next):
    path_lower = request.url.path.lower()
    if any(path_lower.startswith(hp) or hp in path_lower for hp in _HONEYPOT_PATHS):
        forwarded = request.headers.get("x-forwarded-for")
        client_ip = (
            forwarded.split(",")[0].strip()
            if forwarded
            else (request.client.host if request.client else "unknown")
        )
        send_security_alert(
            "🕵️ Honeypot Exploit Scanner Detected",
            {
                "IP Address": client_ip,
                "Path Probed": request.url.path,
                "Method": request.method,
                "User-Agent": (request.headers.get("user-agent") or "")[:120],
            },
        )
        return _apply_security_headers(
            JSONResponse(status_code=404, content={"detail": "Not found"})
        )

    response = await call_next(request)
    return _apply_security_headers(response)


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
        "docs": "/docs",
        "status": "Online"
    }
