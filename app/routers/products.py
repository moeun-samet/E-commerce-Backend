from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional
from app.core.database import get_db
from app.models.order import OrderItem
from app.models.product import Product
from app.models.user import User
from app.schemas.product import (
    ProductResponse,
    PublicProductResponse,
    ProductCreate,
    ProductUpdate,
)
from app.routers.auth import require_admin, require_any_permission, require_permission, require_staff
from app.services.backup_restore_service import is_auto_reload_enabled, protect_or_archive_delete
from app.services.google_sheets_service import schedule_auto_sync_in_background
from app.services.realtime import realtime_hub
from app.services.telegram_security_service import send_security_alert

router = APIRouter(prefix="/products", tags=["Products"])

@router.get("", response_model=List[PublicProductResponse])
def get_products(
    category: Optional[str] = Query(None, description="Filter by category e.g. Burgers, Pizza, Drinks"),
    search: Optional[str] = Query(None, description="Search by product name or barcode"),
    featured: Optional[bool] = Query(None, description="Filter featured items"),
    db: Session = Depends(get_db)
):
    """Public: Retrieve products list with optional category, search, and featured filters."""
    query = db.query(Product)
    if category and category.lower() != "all":
        query = query.filter(Product.category == category)
    if search:
        query = query.filter(
            (Product.name.ilike(f"%{search}%")) | (Product.barcode == search)
        )
    if featured is not None:
        query = query.filter(Product.is_featured == featured)
    return query.all()

@router.get("/admin/all", response_model=List[ProductResponse])
def get_all_products_admin(
    current_user: User = Depends(require_any_permission("products", "pos")),
    db: Session = Depends(get_db),
):
    return db.query(Product).order_by(Product.name.asc()).all()

@router.get("/categories", response_model=List[str])
def get_categories(db: Session = Depends(get_db)):
    """Public: Retrieve distinct product categories."""
    categories = db.query(Product.category).distinct().all()
    return [c[0] for c in categories]

@router.get("/{product_id}", response_model=PublicProductResponse)
def get_product(product_id: int, db: Session = Depends(get_db)):
    """Public: Retrieve single product by ID."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product

@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
def create_product(
    product_in: ProductCreate, 
    current_user: User = Depends(require_permission("products")),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / Cashier creates a new product."""
    payload = product_in.model_dump()
    if payload.get("barcode") is not None:
        payload["barcode"] = payload["barcode"].strip() or None
    if payload.get("barcode"):
        dup = db.query(Product).filter(Product.barcode == payload["barcode"]).first()
        if dup:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Barcode already exists")
    product = Product(**payload)
    db.add(product)
    db.commit()
    db.refresh(product)
    _publish_product_update(product)
    schedule_auto_sync_in_background()
    return product

@router.put("/{product_id}", response_model=ProductResponse)
def update_product(
    product_id: int, 
    product_in: ProductUpdate, 
    current_user: User = Depends(require_permission("products")),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / Cashier updates an existing product."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    updates = product_in.model_dump(exclude_unset=True)
    if "barcode" in updates:
        updates["barcode"] = (updates["barcode"] or "").strip() or None
        if updates["barcode"]:
            dup = (
                db.query(Product)
                .filter(Product.barcode == updates["barcode"], Product.id != product_id)
                .first()
            )
            if dup:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Barcode already exists")
    for key, value in updates.items():
        setattr(product, key, value)
    db.commit()
    db.refresh(product)
    _publish_product_update(product)
    schedule_auto_sync_in_background()
    return product

@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int, 
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin deletes a product."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    deleted_name = product.name
    if not is_auto_reload_enabled(db):
        has_orders = db.query(OrderItem.id).filter(OrderItem.product_id == product_id).first()
        if has_orders:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot delete product that already has historical orders. Set stock to 0 instead.",
            )
    auto_reloaded = protect_or_archive_delete(db, "product", product, current_user.email)
    if auto_reloaded:
        return None
    db.delete(product)
    db.commit()
    realtime_hub.publish(
        "catalog",
        {"type": "product.deleted", "data": {"product_id": product_id}},
    )
    schedule_auto_sync_in_background()
    send_security_alert(
        "🗑️ Product Deleted",
        {
            "Product": f"#{product_id} {deleted_name}",
            "Deleted By": current_user.email,
        },
    )
    realtime_hub.publish(
        "orders",
        {"type": "product.deleted", "data": {"product_id": product_id}},
    )
    return None


def _publish_product_update(product: Product) -> None:
    event = {
        "type": "product.updated",
        "data": {"product_id": product.id, "stock": product.stock},
    }
    realtime_hub.publish("catalog", event)
    realtime_hub.publish("inventory", event)
    realtime_hub.publish("orders", event)
