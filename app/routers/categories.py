from fastapi import APIRouter, Depends, HTTPException, Request, Response, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from app.core.cache import cache_get, cache_set_json_bytes, invalidate_catalog_cache
from app.core.database import get_db
from app.models.category import Category
from app.schemas.category import CategoryCreate, CategoryUpdate, CategoryResponse
from app.routers.auth import require_admin, require_permission
from app.models.user import User, UserRole
from app.services.backup_restore_service import protect_or_archive_delete
from app.services.telegram_security_service import send_security_alert

router = APIRouter(prefix="/categories", tags=["Categories"])

_PUBLIC_CACHE_HEADER = "public, max-age=60, stale-while-revalidate=120"

@router.get("", response_model=List[CategoryResponse])
@router.get("/", response_model=List[CategoryResponse])
def get_categories(
    request: Request,
    active_only: bool = Query(False, description="Filter only active categories"),
    db: Session = Depends(get_db)
):
    """List all categories with optional active filter."""
    cache_key = f"categories:list:{active_only}"
    cached = cache_get(cache_key)
    if cached is not None:
        body, etag = cached
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag, "Cache-Control": _PUBLIC_CACHE_HEADER})
        return Response(content=body, media_type="application/json", headers={"ETag": etag, "Cache-Control": _PUBLIC_CACHE_HEADER})
    query = db.query(Category)
    if active_only:
        query = query.filter(Category.is_active == True)
    rows = query.order_by(Category.display_order.asc(), Category.name.asc()).all()
    serialized = [CategoryResponse.model_validate(r).model_dump(mode="json") for r in rows]
    body, etag = cache_set_json_bytes(cache_key, serialized, ttl_seconds=120.0)
    return Response(content=body, media_type="application/json", headers={"ETag": etag, "Cache-Control": _PUBLIC_CACHE_HEADER})

@router.get("/{category_id}", response_model=CategoryResponse)
def get_category_by_id(category_id: int, db: Session = Depends(get_db)):
    """Retrieve category details by ID."""
    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    return category

@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    category_in: CategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("categories"))
):
    """🔒 Protected endpoint: Create a new category (Admin or permitted Staff)."""
    
    existing = db.query(Category).filter(
        (Category.name == category_in.name) | (Category.slug == category_in.slug)
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Category name or slug already exists")
    
    category = Category(**category_in.dict())
    db.add(category)
    db.commit()
    db.refresh(category)
    invalidate_catalog_cache()
    return category

@router.put("/{category_id}", response_model=CategoryResponse)
def update_category(
    category_id: int,
    category_in: CategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("categories"))
):
    """🔒 Protected endpoint: Update category (Admin or permitted Staff)."""
    
    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    
    update_data = category_in.dict(exclude_unset=True)
    if "name" in update_data or "slug" in update_data:
        new_name = update_data.get("name", category.name)
        new_slug = update_data.get("slug", category.slug)
        clash = (
            db.query(Category)
            .filter(
                Category.id != category_id,
                (Category.name == new_name) | (Category.slug == new_slug),
            )
            .first()
        )
        if clash:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Category name or slug already exists",
            )
    for field, value in update_data.items():
        setattr(category, field, value)
    
    db.commit()
    db.refresh(category)
    invalidate_catalog_cache()
    return category

@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin)
):
    """🔒 Protected endpoint: Delete category (Admin only)."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin permission required")
    
    category = db.query(Category).filter(Category.id == category_id).first()
    if not category:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    
    cat_name = category.name
    auto_reloaded = protect_or_archive_delete(db, "category", category, current_user.email)
    if auto_reloaded:
        return None

    db.delete(category)
    db.commit()
    invalidate_catalog_cache()
    send_security_alert(
        "🗑️ Category Deleted",
        {"Category": f"#{category_id} {cat_name}", "Deleted By": current_user.email},
    )
    return None
