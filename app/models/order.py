import enum
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.core.database import Base

class OrderStatus(str, enum.Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    PREPARING = "PREPARING"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"

class OrderType(str, enum.Enum):
    DELIVERY = "DELIVERY"
    DINE_IN = "DINE_IN"
    TAKEAWAY = "TAKEAWAY"

class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    order_type = Column(String, default=OrderType.DELIVERY.value)
    
    # Financials
    subtotal = Column(Float, nullable=False)
    delivery_fee = Column(Float, default=1.50)
    discount = Column(Float, default=0.0)
    total_amount = Column(Float, nullable=False)
    payment_method = Column(String, default="Cash on Delivery")
    payment_status = Column(String, default="PENDING") # "PENDING" or "PAID"
    
    # Delivery Info
    status = Column(String, default=OrderStatus.PENDING.value)
    delivery_address = Column(String, nullable=False)
    delivery_note = Column(String, nullable=True)
    contact_phone = Column(String, nullable=False)
    delivery_latitude = Column(Float, nullable=True)
    delivery_longitude = Column(Float, nullable=True)
    
    # Driver Info
    driver_user_id = Column(Integer, nullable=True, index=True)
    driver_name = Column(String, nullable=True)
    driver_phone = Column(String, nullable=True)
    driver_avatar = Column(String, nullable=True)
    driver_plate_number = Column(String, nullable=True)
    driver_accept_status = Column(String, nullable=True) # "PENDING", "ACCEPTED", "DECLINED"
    estimated_delivery_minutes = Column(Integer, default=25)
    driver_latitude = Column(Float, nullable=True)
    driver_longitude = Column(Float, nullable=True)
    driver_location_updated_at = Column(DateTime(timezone=True), nullable=True)
    
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")

class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)
    product_name = Column(String, nullable=False)
    product_image = Column(String, nullable=True)
    quantity = Column(Integer, default=1)
    unit_price = Column(Float, nullable=False)
    subtotal = Column(Float, nullable=False)

    order = relationship("Order", back_populates="items")
