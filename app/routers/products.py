from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional
from app.core.database import get_db
from app.models.product import Product
from app.models.user import User
from app.schemas.product import ProductResponse, ProductCreate, ProductUpdate
from app.routers.auth import get_current_user

router = APIRouter(prefix="/products", tags=["Products"])

@router.get("", response_model=List[ProductResponse])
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

@router.get("/categories", response_model=List[str])
def get_categories(db: Session = Depends(get_db)):
    """Public: Retrieve distinct product categories."""
    categories = db.query(Product.category).distinct().all()
    return [c[0] for c in categories]

@router.get("/{product_id}", response_model=ProductResponse)
def get_product(product_id: int, db: Session = Depends(get_db)):
    """Public: Retrieve single product by ID."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product

@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
def create_product(
    product_in: ProductCreate, 
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / Cashier creates a new product."""
    product = Product(**product_in.dict())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product

@router.put("/{product_id}", response_model=ProductResponse)
def update_product(
    product_id: int, 
    product_in: ProductUpdate, 
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / Cashier updates an existing product."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    for key, value in product_in.dict(exclude_unset=True).items():
        setattr(product, key, value)
    db.commit()
    db.refresh(product)
    return product

@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int, 
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin deletes a product."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    db.delete(product)
    db.commit()
    return None
