from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime

class ProductBase(BaseModel):
    barcode: Optional[str] = None
    name: str
    description: Optional[str] = None
    price: float = Field(ge=0)
    cost_price: Optional[float] = Field(default=None, ge=0)
    original_price: Optional[float] = Field(default=None, ge=0)
    image_url: Optional[str] = None
    category: str
    rating: Optional[float] = Field(default=4.8, ge=0, le=5)
    delivery_time_mins: Optional[int] = Field(default=20, ge=0)
    is_featured: Optional[bool] = False
    stock: Optional[int] = Field(default=100, ge=0)

class ProductCreate(ProductBase):
    pass

class ProductUpdate(BaseModel):
    barcode: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = Field(default=None, ge=0)
    cost_price: Optional[float] = Field(default=None, ge=0)
    original_price: Optional[float] = Field(default=None, ge=0)
    image_url: Optional[str] = None
    category: Optional[str] = None
    rating: Optional[float] = Field(default=None, ge=0, le=5)
    delivery_time_mins: Optional[int] = Field(default=None, ge=0)
    is_featured: Optional[bool] = None
    stock: Optional[int] = Field(default=None, ge=0)

class ProductResponse(ProductBase):
    id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class PublicProductResponse(BaseModel):
    barcode: Optional[str] = None
    name: str
    description: Optional[str] = None
    price: float
    original_price: Optional[float] = None
    image_url: Optional[str] = None
    category: str
    rating: Optional[float] = 4.8
    delivery_time_mins: Optional[int] = 20
    is_featured: Optional[bool] = False
    stock: Optional[int] = 100
    id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True
