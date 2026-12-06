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


def _extract_image_url(raw_val: Any) -> Optional[str]:
    text = str(raw_val or "").strip()
    if not text:
        return None
    m = re.match(r'^=IMAGE\(\s*"([^"]+)"', text, flags=re.IGNORECASE)
    if m:
        text = m.group(1).strip()
    return text if text.startswith(("http://", "https://")) else None


def _style_worksheet(spreadsheet, ws, headers: List[str], total_rows: int) -> None:
    """Apply clean table formatting, frozen header, zebra rows, currency format, and image row heights."""
    if total_rows < 1 or not headers:
        return

    sheet_id = ws.id
    num_cols = len(headers)
    has_images = "Image" in headers
    data_row_height = 84 if has_images else 32

    requests_payload: List[Dict[str, Any]] = [
        {
            "updateSheetProperties": {
                "properties": {
                    "sheetId": sheet_id,
                    "gridProperties": {"frozenRowCount": 1},
                },
                "fields": "gridProperties.frozenRowCount",
            }
        },
        {
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_cols,
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 0.118, "green": 0.306, "blue": 0.239},
                        "textFormat": {
                            "foregroundColor": {"red": 1.0, "green": 1.0, "blue": 1.0},
                            "fontSize": 10,
                            "bold": True,
                        },
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat,horizontalAlignment,verticalAlignment)",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {
                    "sheetId": sheet_id,
                    "dimension": "ROWS",
                    "startIndex": 0,
                    "endIndex": 1,
                },
                "properties": {"pixelSize": 38},
                "fields": "pixelSize",
            }
        },
        {
            "updateBorders": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": total_rows,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_cols,
                },
                "top": {"style": "SOLID_MEDIUM", "color": {"red": 0.118, "green": 0.306, "blue": 0.239}},
                "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.118, "green": 0.306, "blue": 0.239}},
                "left": {"style": "SOLID_MEDIUM", "color": {"red": 0.118, "green": 0.306, "blue": 0.239}},
                "right": {"style": "SOLID_MEDIUM", "color": {"red": 0.118, "green": 0.306, "blue": 0.239}},
                "innerHorizontal": {"style": "SOLID", "color": {"red": 0.80, "green": 0.84, "blue": 0.88}},
                "innerVertical": {"style": "SOLID", "color": {"red": 0.80, "green": 0.84, "blue": 0.88}},
            }
        },
        {
            "updateBorders": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": num_cols,
                },
                "bottom": {"style": "SOLID_MEDIUM", "color": {"red": 0.078, "green": 0.216, "blue": 0.169}},
                "innerVertical": {"style": "SOLID", "color": {"red": 0.169, "green": 0.416, "blue": 0.329}},
            }
        },
        {
            "autoResizeDimensions": {
                "dimensions": {
                    "sheetId": sheet_id,
                    "dimension": "COLUMNS",
                    "startIndex": 0,
                    "endIndex": num_cols,
                }
            }
        },
    ]

    if total_rows > 1:
        requests_payload.append(
            {
                "repeatCell": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": 1,
                        "endRowIndex": total_rows,
                        "startColumnIndex": 0,
                        "endColumnIndex": num_cols,
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": {"red": 1.0, "green": 1.0, "blue": 1.0},
                            "verticalAlignment": "MIDDLE",
                            "wrapStrategy": "WRAP",
                            "textFormat": {"fontSize": 10},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,verticalAlignment,wrapStrategy,textFormat.fontSize)",
                }
            }
        )
        # Subtle zebra striping on even data rows
        for row_idx in range(2, total_rows, 2):
            requests_payload.append(
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": row_idx,
                            "endRowIndex": row_idx + 1,
                            "startColumnIndex": 0,
                            "endColumnIndex": num_cols,
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "backgroundColor": {"red": 0.973, "green": 0.980, "blue": 0.988},
                            }
                        },
                        "fields": "userEnteredFormat.backgroundColor",
                    }
                }
            )
        requests_payload.append(
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "ROWS",
                        "startIndex": 1,
                        "endIndex": total_rows,
                    },
                    "properties": {"pixelSize": data_row_height},
                    "fields": "pixelSize",
                }
            }
        )

        for center_col_name in ("ID", "Stock", "In Stock", "Active", "Success"):
            if center_col_name in headers:
                c_idx = headers.index(center_col_name)
                requests_payload.append(
                    {
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_id,
                                "startRowIndex": 1,
                                "endRowIndex": total_rows,
                                "startColumnIndex": c_idx,
                                "endColumnIndex": c_idx + 1,
                            },
                            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                            "fields": "userEnteredFormat.horizontalAlignment",
                        }
                    }
                )

        for money_col_name in ("Price", "Cost", "Total ($)"):
            if money_col_name in headers:
                m_idx = headers.index(money_col_name)
                requests_payload.append(
                    {
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_id,
                                "startRowIndex": 1,
                                "endRowIndex": total_rows,
                                "startColumnIndex": m_idx,
                                "endColumnIndex": m_idx + 1,
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "numberFormat": {"type": "CURRENCY", "pattern": "$#,##0.00"},
                                    "horizontalAlignment": "RIGHT",
                                }
                            },
                            "fields": "userEnteredFormat(numberFormat,horizontalAlignment)",
                        }
                    }
                )

    if has_images:
        img_col = headers.index("Image")
        requests_payload.append(
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": img_col,
                        "endIndex": img_col + 1,
                    },
                    "properties": {"pixelSize": 108},
                    "fields": "pixelSize",
                }
            }
        )
        if total_rows > 1:
            requests_payload.append(
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": 1,
                            "endRowIndex": total_rows,
                            "startColumnIndex": img_col,
                            "endColumnIndex": img_col + 1,
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "horizontalAlignment": "CENTER",
                                "verticalAlignment": "MIDDLE",
                                "backgroundColor": {"red": 0.973, "green": 0.980, "blue": 0.988},
                                "padding": {"top": 6, "bottom": 6, "left": 8, "right": 8},
                            }
                        },
                        "fields": "userEnteredFormat(horizontalAlignment,verticalAlignment,backgroundColor,padding)",
                    }
                }
            )
            requests_payload.append(
                {
                    "updateBorders": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": 1,
                            "endRowIndex": total_rows,
                            "startColumnIndex": img_col,
                            "endColumnIndex": img_col + 1,
                        },
                        "top": {"style": "SOLID", "color": {"red": 0.58, "green": 0.64, "blue": 0.72}},
                        "bottom": {"style": "SOLID", "color": {"red": 0.58, "green": 0.64, "blue": 0.72}},
                        "left": {"style": "SOLID", "color": {"red": 0.58, "green": 0.64, "blue": 0.72}},
                        "right": {"style": "SOLID", "color": {"red": 0.58, "green": 0.64, "blue": 0.72}},
                        "innerHorizontal": {"style": "SOLID", "color": {"red": 0.58, "green": 0.64, "blue": 0.72}},
                    }
                }
            )

    try:
        spreadsheet.batch_update({"requests": requests_payload})
    except Exception:
        pass

    try:
        spreadsheet.batch_update(
            {
                "requests": [
                    {
                        "setBasicFilter": {
                            "filter": {
                                "range": {
                                    "sheetId": sheet_id,
                                    "startRowIndex": 0,
                                    "endRowIndex": total_rows,
                                    "startColumnIndex": 0,
                                    "endColumnIndex": num_cols,
                                }
                            }
                        }
                    }
                ]
            }
        )
    except Exception:
        pass


def _upsert_worksheet(spreadsheet, title: str, headers: List[str], rows: List[List[Any]]) -> None:
    try:
        ws = spreadsheet.worksheet(title)
    except Exception:
        ws = spreadsheet.add_worksheet(
            title=title,
            rows=max(len(rows) + 20, 100),
            cols=max(len(headers), 10),
        )
    needed_rows = max(len(rows) + 20, 100)
    needed_cols = max(len(headers), 10)
    if ws.row_count < needed_rows or ws.col_count < needed_cols:
        ws.resize(rows=max(ws.row_count, needed_rows), cols=max(ws.col_count, needed_cols))
    ws.clear()
    payload = [headers] + rows
    ws.update(values=payload, range_name="A1", value_input_option="USER_ENTERED")
    _style_worksheet(spreadsheet, ws, headers, len(payload))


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
    product_rows = []
    for p in products:
        img_url = (p.image_url or "").strip()
        img_formula = (
            f'=IMAGE("{img_url.replace(chr(34), "")}", 4, 68, 68)'
            if img_url.startswith(("http://", "https://"))
            else ""
        )
        product_rows.append(
            [
                p.id,
                p.name,
                p.category or "",
                float(p.price or 0),
                float(p.cost_price or 0),
                int(p.stock or 0),
                p.barcode or "",
                "Yes" if (p.stock or 0) > 0 else "No",
                img_formula,
            ]
        )
    _upsert_worksheet(
        spreadsheet,
        "Products",
        ["ID", "Name", "Category", "Price", "Cost", "Stock", "Barcode", "In Stock", "Image"],
        product_rows,
    )

    categories = db.query(Category).order_by(Category.id.asc()).all()
    category_rows = []
    for c in categories:
        cat_img = (c.image_url or "").strip()
        cat_formula = (
            f'=IMAGE("{cat_img.replace(chr(34), "")}", 4, 68, 68)'
            if cat_img.startswith(("http://", "https://"))
            else ""
        )
        category_rows.append([c.id, c.name, c.description or "", cat_formula])
    _upsert_worksheet(
        spreadsheet,
        "Categories",
        ["ID", "Name", "Description", "Image"],
        category_rows,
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
            or setting.storage_provider != "google_sheets"
            or not setting.auto_sync_sheets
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


_SYNC_LOCK = threading.Lock()
_SYNC_PENDING = False


def schedule_auto_sync_in_background() -> None:
    global _SYNC_PENDING
    with _SYNC_LOCK:
        if _SYNC_PENDING:
            return
        _SYNC_PENDING = True

    def _runner():
        global _SYNC_PENDING
        from app.core.database import SessionLocal

        try:
            with SessionLocal() as bg_db:
                trigger_auto_sync_if_enabled(bg_db)
        finally:
            with _SYNC_LOCK:
                _SYNC_PENDING = False

    threading.Thread(target=_runner, daemon=True).start()


def pull_catalog_from_sheet(db: Session, sheet_id: str) -> Dict[str, int]:
    client = _get_gspread_client()
    spreadsheet = client.open_by_key(sheet_id)

    updated_categories = 0
    try:
        cat_ws = spreadsheet.worksheet("Categories")
        for row in cat_ws.get_all_records(value_render_option="FORMULA"):
            name = str(row.get("Name") or "").strip()
            if not name:
                continue
            existing = db.query(Category).filter(Category.name == name).first()
            desc = str(row.get("Description") or "").strip() or None
            cat_image_url = _extract_image_url(row.get("Image") or row.get("Image URL"))
            if existing:
                existing.description = desc
                if cat_image_url:
                    existing.image_url = cat_image_url
            else:
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"cat-{updated_categories + 1}"
                db.add(Category(name=name, slug=slug, description=desc, image_url=cat_image_url, is_active=True))
            updated_categories += 1
    except Exception:
        pass

    updated_branches = 0
    try:
        branch_ws = spreadsheet.worksheet("Branches")
        for idx, row in enumerate(branch_ws.get_all_records()):
            name = str(row.get("Name") or "").strip()
            if not name:
                continue
            existing = db.query(Branch).filter(Branch.name == name).first()
            address = str(row.get("Address") or "").strip() or "Phnom Penh"
            phone = str(row.get("Phone") or "").strip() or "000000000"
            is_active = str(row.get("Active") or "Yes").strip().lower() in {"yes", "true", "1"}
            if existing:
                existing.address = address
                existing.phone = phone
                existing.is_active = is_active
            else:
                code = f"BR-{idx + 1}-{re.sub(r'[^A-Z0-9]', '', name.upper())[:4]}"
                db.add(Branch(name=name, code=code, address=address, phone=phone, is_active=is_active))
            updated_branches += 1
    except Exception:
        pass

    updated_products = 0
    try:
        prod_ws = spreadsheet.worksheet("Products")
        for row in prod_ws.get_all_records(value_render_option="FORMULA"):
            name = str(row.get("Name") or "").strip()
            if not name:
                continue
            raw_id = row.get("ID")
            existing = None
            if raw_id not in (None, ""):
                try:
                    existing = db.query(Product).filter(Product.id == int(raw_id)).first()
                except Exception:
                    existing = None
            if not existing:
                existing = db.query(Product).filter(Product.name == name).first()
            try:
                price = max(0.0, float(str(row.get("Price") or 0).replace("$", "").replace(",", "").strip() or 0))
            except ValueError:
                price = 0.0
            try:
                raw_cost = str(row.get("Cost") or 0).replace("$", "").replace(",", "").strip()
                cost_price = max(0.0, float(raw_cost)) or None if raw_cost else None
            except ValueError:
                cost_price = None
            try:
                stock = max(0, int(float(str(row.get("Stock") or 0).replace(",", "").strip() or 0)))
            except ValueError:
                stock = 0
            category = str(row.get("Category") or "General").strip() or "General"
            barcode = str(row.get("Barcode") or "").strip() or None
            image_url = _extract_image_url(row.get("Image") or row.get("Image URL"))
            if existing:
                existing.name = name
                existing.category = category
                existing.price = price
                existing.cost_price = cost_price
                existing.stock = stock
                if barcode:
                    existing.barcode = barcode
                if image_url:
                    existing.image_url = image_url
            else:
                db.add(
                    Product(
                        name=name,
                        category=category,
                        price=price,
                        cost_price=cost_price,
                        stock=stock,
                        barcode=barcode,
                        image_url=image_url,
                    )
                )
            updated_products += 1
    except Exception:
        pass

    db.commit()
    return {
        "categories": updated_categories,
        "branches": updated_branches,
        "products": updated_products,
    }
