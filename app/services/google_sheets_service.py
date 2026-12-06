import json
import os
import re
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.activity_log import LoginActivityLog
from app.models.branch import Branch
from app.models.category import Category
from app.models.order import Order
from app.models.product import Product
from app.models.storage_setting import StorageSetting
from app.models.user import User

DEFAULT_BOT_EMAIL = "attendance-bot@student-attendance-512002.iam.gserviceaccount.com"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def extract_google_sheet_id(raw_value: Optional[str]) -> Optional[str]:
    if not raw_value:
        return None
    text = raw_value.strip()
    if not text:
        return None
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", text)
    if match:
        return match.group(1)
    if re.fullmatch(r"[a-zA-Z0-9-_]{20,}", text):
        return text
    return None


def _load_service_account_info() -> Optional[Dict[str, Any]]:
    raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        return None
    if raw.startswith("{"):
        try:
            return json.loads(raw)
        except Exception:
            return None
    if os.path.isfile(raw):
        try:
            with open(raw, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return None
    return None


def get_bot_email() -> str:
    info = _load_service_account_info()
    if info and info.get("client_email"):
        return str(info["client_email"])
    return os.getenv("GOOGLE_BOT_EMAIL", DEFAULT_BOT_EMAIL)


def is_google_credentials_configured() -> bool:
    return _load_service_account_info() is not None


def _get_gspread_client():
    info = _load_service_account_info()
    if not info:
        raise RuntimeError(
            "GOOGLE_SERVICE_ACCOUNT_JSON is not configured on the server."
        )
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise RuntimeError(
            "gspread or google-auth is not installed on the server."
        ) from exc

    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds)


def _upsert_worksheet(spreadsheet, title: str, headers: List[str], rows: List[List[Any]]) -> None:
    try:
        ws = spreadsheet.worksheet(title)
    except Exception:
        ws = spreadsheet.add_worksheet(
            title=title,
            rows=max(len(rows) + 20, 100),
            cols=max(len(headers), 10),
        )
    ws.clear()
    payload = [headers] + rows
    ws.update("A1", payload, value_input_option="USER_ENTERED")


def sync_all_data_to_sheet(db: Session, sheet_id: str) -> Dict[str, int]:
    client = _get_gspread_client()
    spreadsheet = client.open_by_key(sheet_id)

    orders = db.query(Order).order_by(Order.id.desc()).all()
    order_rows = [
        [
            o.id,
            o.order_type or "DELIVERY",
            o.status,
            float(o.total_amount or 0),
            o.payment_method or "Cash",
            o.contact_phone or "",
            o.delivery_address or "",
            o.delivery_note or "",
            o.driver_name or "",
            o.created_at.isoformat() if o.created_at else "",
        ]
        for o in orders
    ]
    _upsert_worksheet(
        spreadsheet,
        "Orders",
        [
            "ID",
            "Type",
            "Status",
            "Total Amount",
            "Payment",
            "Phone",
            "Address",
            "Note",
            "Driver",
            "Created At",
        ],
        order_rows,
    )

    products = db.query(Product).order_by(Product.id.asc()).all()
    product_rows = [
        [
            p.id,
            p.name,
            p.category or "",
            float(p.price or 0),
            float(p.cost_price or 0),
            int(p.stock or 0),
            p.barcode or "",
            "Yes" if (p.stock or 0) > 0 else "No",
        ]
        for p in products
    ]
    _upsert_worksheet(
        spreadsheet,
        "Products",
        ["ID", "Name", "Category", "Price", "Cost", "Stock", "Barcode", "In Stock"],
        product_rows,
    )

    categories = db.query(Category).order_by(Category.id.asc()).all()
    _upsert_worksheet(
        spreadsheet,
        "Categories",
        ["ID", "Name", "Description"],
        [[c.id, c.name, c.description or ""] for c in categories],
    )

    branches = db.query(Branch).order_by(Branch.id.asc()).all()
    _upsert_worksheet(
        spreadsheet,
        "Branches",
        ["ID", "Name", "Address", "Phone", "Active"],
        [
            [
                b.id,
                b.name,
                b.address or "",
                b.phone or "",
                "Yes" if b.is_active else "No",
            ]
            for b in branches
        ],
    )

    users = db.query(User).order_by(User.id.asc()).all()
    _upsert_worksheet(
        spreadsheet,
        "Users",
        ["ID", "Email", "Full Name", "Phone", "Role", "Active", "Created At"],
        [
            [
                u.id,
                u.email,
                u.full_name or "",
                u.phone or "",
                u.role,
                "Yes" if u.is_active else "No",
                u.created_at.isoformat() if u.created_at else "",
            ]
            for u in users
        ],
    )

    logs = (
        db.query(LoginActivityLog)
        .order_by(LoginActivityLog.created_at.desc())
        .limit(200)
        .all()
    )
    _upsert_worksheet(
        spreadsheet,
        "ActivityLogs",
        ["ID", "Email", "Full Name", "Role", "Method", "Status", "IP", "Time"],
        [
            [
                l.id,
                l.email,
                l.full_name or "",
                l.role or "",
                l.login_method,
                l.status,
                l.ip_address or "",
                l.created_at.isoformat() if l.created_at else "",
            ]
            for l in logs
        ],
    )

    return {
        "orders": len(order_rows),
        "products": len(product_rows),
        "categories": len(categories),
        "branches": len(branches),
        "users": len(users),
        "activity_logs": len(logs),
    }


def get_or_create_storage_setting(db: Session) -> StorageSetting:
    setting = db.query(StorageSetting).order_by(StorageSetting.id.asc()).first()
    if not setting:
        setting = StorageSetting(storage_provider="neon", auto_sync_sheets=True)
        db.add(setting)
        db.commit()
        db.refresh(setting)
    return setting


def trigger_auto_sync_if_enabled(db: Session) -> None:
    try:
        setting = db.query(StorageSetting).order_by(StorageSetting.id.asc()).first()
        if (
            not setting
            or not setting.google_sheet_id
            or not (setting.auto_sync_sheets or setting.storage_provider == "google_sheets")
            or not is_google_credentials_configured()
        ):
            return
        sync_all_data_to_sheet(db, setting.google_sheet_id)
        setting.last_synced_at = datetime.now(timezone.utc)
        setting.last_sync_status = "success"
        setting.last_sync_error = None
        db.commit()
    except Exception as exc:
        try:
            setting = db.query(StorageSetting).order_by(StorageSetting.id.asc()).first()
            if setting:
                setting.last_sync_status = "error"
                setting.last_sync_error = str(exc)[:500]
                db.commit()
        except Exception:
            db.rollback()


def schedule_auto_sync_in_background() -> None:
    def _runner():
        from app.core.database import SessionLocal

        with SessionLocal() as bg_db:
            trigger_auto_sync_if_enabled(bg_db)

    threading.Thread(target=_runner, daemon=True).start()
