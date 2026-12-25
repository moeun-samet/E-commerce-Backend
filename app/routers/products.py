from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session
from typing import List, Optional
from app.core.cache import cache_get, cache_set_json_bytes, invalidate_catalog_cache
from app.core.database import get_db
from app.models.branch import Branch
from app.models.category import Category
from app.models.order import OrderItem
from app.models.product import Product
from app.models.user import User
from app.schemas.branch import BranchResponse
from app.schemas.category import CategoryResponse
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

_PUBLIC_CACHE_HEADER = "public, max-age=30, stale-while-revalidate=60"


def _cached_json_response(request: Request, body: bytes, etag: str, cache_control: str = _PUBLIC_CACHE_HEADER) -> Response:
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={"ETag": etag, "Cache-Control": cache_control},
        )
    return Response(
        content=body,
        media_type="application/json",
        headers={"ETag": etag, "Cache-Control": cache_control},
    )


def build_bootstrap_payload(db: Session) -> dict:
    """Build combined catalog payload (categories, branches, products)."""
    categories = (
        db.query(Category)
        .filter(Category.is_active == True)  # noqa: E712
        .order_by(Category.display_order.asc(), Category.name.asc())
        .all()
    )
    branches = (
        db.query(Branch)
        .filter(Branch.is_active == True)  # noqa: E712
        .order_by(Branch.name.asc())
        .all()
    )
    products = db.query(Product).all()
    return {
        "categories": [CategoryResponse.model_validate(c).model_dump(mode="json") for c in categories],
        "branches": [BranchResponse.model_validate(b).model_dump(mode="json") for b in branches],
        "products": [PublicProductResponse.model_validate(p).model_dump(mode="json") for p in products],
    }


@router.get("", response_model=List[PublicProductResponse])
def get_products(
    request: Request,
    category: Optional[str] = Query(None, description="Filter by category e.g. Burgers, Pizza, Drinks"),
    search: Optional[str] = Query(None, description="Search by product name or barcode"),
    featured: Optional[bool] = Query(None, description="Filter featured items"),
    db: Session = Depends(get_db)
):
    """Public: Retrieve products list with optional category, search, and featured filters."""
    cache_key = None
    if not search:
        cat_key = (category or "all").strip().lower()
        cache_key = f"products:public:{cat_key}:{featured}"
        cached = cache_get(cache_key)
        if cached is not None:
            return _cached_json_response(request, cached[0], cached[1])

    query = db.query(Product)
    if category and category.lower() != "all":
        query = query.filter(Product.category == category)
    if search:
        query = query.filter(
            (Product.name.ilike(f"%{search}%")) | (Product.barcode == search)
        )
    if featured is not None:
        query = query.filter(Product.is_featured == featured)
    rows = query.all()
    if cache_key:
        serialized = [PublicProductResponse.model_validate(r).model_dump(mode="json") for r in rows]
        body, etag = cache_set_json_bytes(cache_key, serialized, ttl_seconds=60.0)
        return _cached_json_response(request, body, etag)
    return rows


@router.get("/bootstrap")
def get_catalog_bootstrap(request: Request, db: Session = Depends(get_db)):
    """Public: Combined catalog payload (categories, branches, products) in 1 fast request."""
    cache_key = "catalog:bootstrap:v1"
    cached = cache_get(cache_key)
    if cached is not None:
        return _cached_json_response(request, cached[0], cached[1])

    payload = build_bootstrap_payload(db)
    body, etag = cache_set_json_bytes(cache_key, payload, ttl_seconds=60.0)
    return _cached_json_response(request, body, etag)


@router.get("/admin/all", response_model=List[ProductResponse])
def get_all_products_admin(
    request: Request,
    current_user: User = Depends(require_any_permission("products", "pos")),
    db: Session = Depends(get_db),
):
    cache_key = "products:admin:all"
    cached = cache_get(cache_key)
    if cached is not None:
        return _cached_json_response(request, cached[0], cached[1], cache_control="private, no-cache")
    rows = db.query(Product).order_by(Product.name.asc()).all()
    serialized = [ProductResponse.model_validate(r).model_dump(mode="json") for r in rows]
    body, etag = cache_set_json_bytes(cache_key, serialized, ttl_seconds=30.0)
    return _cached_json_response(request, body, etag, cache_control="private, no-cache")

@router.get("/categories", response_model=List[str])
def get_categories(request: Request, db: Session = Depends(get_db)):
    """Public: Retrieve distinct product categories."""
    cache_key = "products:distinct_categories"
    cached = cache_get(cache_key)
    if cached is not None:
        return _cached_json_response(request, cached[0], cached[1])
    categories = [c[0] for c in db.query(Product.category).distinct().all()]
    body, etag = cache_set_json_bytes(cache_key, categories, ttl_seconds=60.0)
    return _cached_json_response(request, body, etag)

@router.get("/{product_id}", response_model=PublicProductResponse)
def get_product(product_id: int, request: Request, db: Session = Depends(get_db)):
    """Public: Retrieve single product by ID."""
    cache_key = f"products:item:{product_id}"
    cached = cache_get(cache_key)
    if cached is not None:
        return _cached_json_response(request, cached[0], cached[1])
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    serialized = PublicProductResponse.model_validate(product).model_dump(mode="json")
    body, etag = cache_set_json_bytes(cache_key, serialized, ttl_seconds=60.0)
    return _cached_json_response(request, body, etag)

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
    invalidate_catalog_cache()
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
    invalidate_catalog_cache()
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
    invalidate_catalog_cache()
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
