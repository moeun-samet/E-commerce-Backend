from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text
from app.core.database import Base

class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    barcode = Column(String, unique=True, index=True, nullable=True) # POS Barcode
    name = Column(String, index=True, nullable=False)
    description = Column(Text, nullable=True)
    price = Column(Float, nullable=False)
    cost_price = Column(Float, nullable=True) # For POS profit reporting
    original_price = Column(Float, nullable=True)
    image_url = Column(String, nullable=True) # Cloudinary URL
    category = Column(String, index=True, nullable=False) # e.g. "Burgers", "Drinks", "Desserts", "Combos"
    rating = Column(Float, default=4.8)
    delivery_time_mins = Column(Integer, default=20)
    is_featured = Column(Boolean, default=False)
    stock = Column(Integer, default=100) # Inventory stock count for POS
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
