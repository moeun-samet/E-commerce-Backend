import json
from datetime import datetime, timezone
from typing import Any, Dict, Tuple

from sqlalchemy.orm import Session

from app.core.cache import invalidate_catalog_cache
from app.models.branch import Branch
from app.models.category import Category
from app.models.deleted_backup import DeletedBackup
from app.models.product import Product
from app.models.security_setting import SecuritySetting
from app.models.user import User
from app.services.realtime import realtime_hub
from app.services.telegram_security_service import send_security_alert


def is_auto_reload_enabled(db: Session) -> bool:
    setting = db.query(SecuritySetting).order_by(SecuritySetting.id.asc()).first()
    return bool(setting and setting.auto_reload_deleted_data)


def _serialize_record(entity_type: str, record: Any) -> Tuple[str, Dict[str, Any]]:
    if entity_type == "product":
        return record.name, {
            "barcode": record.barcode,
            "name": record.name,
            "description": record.description,
            "price": record.price,
            "cost_price": record.cost_price,
            "original_price": record.original_price,
            "image_url": record.image_url,
            "category": record.category,
            "rating": record.rating,
            "delivery_time_mins": record.delivery_time_mins,
            "is_featured": record.is_featured,
            "stock": record.stock,
        }
    if entity_type == "category":
        return record.name, {
            "name": record.name,
            "slug": record.slug,
            "description": record.description,
            "icon_name": record.icon_name,
            "image_url": record.image_url,
            "is_active": record.is_active,
            "display_order": record.display_order,
        }
    if entity_type == "branch":
        return record.name, {
            "name": record.name,
            "code": record.code,
            "address": record.address,
            "phone": record.phone,
            "latitude": record.latitude,
            "longitude": record.longitude,
            "is_active": record.is_active,
            "opening_hours": record.opening_hours,
        }
    if entity_type == "user":
        return record.email, {
            "email": record.email,
            "hashed_password": record.hashed_password,
            "full_name": record.full_name,
            "phone": record.phone,
            "avatar_url": record.avatar_url,
            "role": record.role,
            "google_id": record.google_id,
            "is_active": record.is_active,
            "permissions": record.permissions,
        }
    raise ValueError(f"Unsupported entity type: {entity_type}")


def protect_or_archive_delete(
    db: Session,
    entity_type: str,
    record: Any,
    deleted_by: str,
) -> bool:
    """
    Archive the record into deleted_backups before deletion.
    Returns True if Auto-Reload Guard blocked the delete & immediately reloaded it,
    or False if normal soft-backup delete should proceed.
    """
    label, payload = _serialize_record(entity_type, record)
    auto_reload = is_auto_reload_enabled(db)

    backup = DeletedBackup(
        entity_type=entity_type,
        entity_id=record.id,
        entity_label=label,
        payload_json=json.dumps(payload),
        deleted_by=deleted_by,
        restored_at=datetime.now(timezone.utc) if auto_reload else None,
    )
    db.add(backup)
    db.commit()

    if auto_reload:
        if entity_type == "product":
            realtime_hub.publish(
                "catalog",
                {
                    "type": "product.updated",
                    "data": {"product_id": record.id, "stock": record.stock},
                },
            )
        send_security_alert(
            "🛡️ ANTI-DELETE GUARD: Data Auto-Reloaded!",
            {
                "Type": entity_type.upper(),
                "Item": f"#{record.id} {label}",
                "Triggered By": deleted_by,
                "Status": "Deletion neutralized — data kept & reloaded automatically",
            },
        )
        return True

    return False


def _restore_payload(db: Session, backup: DeletedBackup) -> str:
    data = json.loads(backup.payload_json)
    etype = backup.entity_type

    if etype == "product":
        existing = db.query(Product).filter(Product.name == data["name"]).first()
        if existing:
            if data.get("barcode"):
                bc_clash = db.query(Product).filter(
                    Product.barcode == data["barcode"],
                    Product.id != existing.id,
                ).first()
                if bc_clash:
                    data["barcode"] = f"{data['barcode']}-restored-{backup.id}"
            for k, v in data.items():
                if hasattr(existing, k):
                    setattr(existing, k, v)
        else:
            if data.get("barcode"):
                bc_clash = db.query(Product).filter(Product.barcode == data["barcode"]).first()
                if bc_clash:
                    data["barcode"] = f"{data['barcode']}-restored-{backup.id}"
            db.add(Product(**data))
    elif etype == "category":
        existing = db.query(Category).filter(Category.name == data["name"]).first()
        if existing:
            if data.get("slug"):
                slug_clash = db.query(Category).filter(
                    Category.slug == data["slug"],
                    Category.id != existing.id,
                ).first()
                if slug_clash:
                    data["slug"] = f"{data['slug']}-{backup.id}"
            for k, v in data.items():
                if hasattr(existing, k):
                    setattr(existing, k, v)
        else:
            slug_clash = db.query(Category).filter(Category.slug == data["slug"]).first()
            if slug_clash:
                data["slug"] = f"{data['slug']}-{backup.id}"
            db.add(Category(**data))
    elif etype == "branch":
        existing = db.query(Branch).filter(Branch.name == data["name"]).first()
        if existing:
            if data.get("code"):
                code_clash = db.query(Branch).filter(
                    Branch.code == data["code"],
                    Branch.id != existing.id,
                ).first()
                if code_clash:
                    data["code"] = f"{data['code']}-{backup.id}"
            for k, v in data.items():
                if hasattr(existing, k):
                    setattr(existing, k, v)
        else:
            code_clash = db.query(Branch).filter(Branch.code == data["code"]).first()
            if code_clash:
                data["code"] = f"{data['code']}-{backup.id}"
            db.add(Branch(**data))
    elif etype == "user":
        existing = db.query(User).filter(User.email == data["email"]).first()
        if existing:
            if data.get("google_id"):
                gid_clash = db.query(User).filter(
                    User.google_id == data["google_id"],
                    User.id != existing.id,
                ).first()
                if gid_clash:
                    data["google_id"] = None
            for k, v in data.items():
                if hasattr(existing, k):
                    setattr(existing, k, v)
        else:
            if data.get("google_id"):
                gid_clash = db.query(User).filter(User.google_id == data["google_id"]).first()
                if gid_clash:
                    data["google_id"] = None
            db.add(User(**data))
    else:
        raise ValueError(f"Unsupported entity type: {etype}")

    backup.restored_at = datetime.now(timezone.utc)
    return backup.entity_label


def restore_single_backup(db: Session, backup_id: int, restored_by: str) -> DeletedBackup:
    backup = db.query(DeletedBackup).filter(DeletedBackup.id == backup_id).first()
    if not backup:
        raise LookupError("Backup record not found")

    label = _restore_payload(db, backup)
    db.commit()
    db.refresh(backup)
    invalidate_catalog_cache()

    if backup.entity_type == "product":
        realtime_hub.publish("catalog", {"type": "product.restored", "data": {"name": label}})

    send_security_alert(
        "♻️ Deleted Data Reloaded / Restored",
        {
            "Type": backup.entity_type.upper(),
            "Item": label,
            "Restored By": restored_by,
        },
    )
    return backup


def restore_all_backups(db: Session, restored_by: str) -> int:
    pending = (
        db.query(DeletedBackup)
        .filter(DeletedBackup.restored_at.is_(None))
        .order_by(DeletedBackup.id.asc())
        .all()
    )
    order_priority = {"category": 0, "branch": 1, "product": 2, "user": 3}
    pending.sort(key=lambda b: (order_priority.get(b.entity_type, 9), b.id))

    count = 0
    for backup in pending:
        try:
            with db.begin_nested():
                _restore_payload(db, backup)
                db.flush()
            count += 1
        except Exception as exc:
            print(f"⚠️ Skipped corrupted/conflicting backup #{backup.id} ({backup.entity_type}): {exc}")

    if count > 0:
        db.commit()
        invalidate_catalog_cache()
        realtime_hub.publish("catalog", {"type": "catalog.restored", "data": {"count": count}})
        send_security_alert(
            "♻️ MASS DATA RECOVERY: All Deleted Items Reloaded!",
            {
                "Restored Count": count,
                "Triggered By": restored_by,
            },
        )
    return count
