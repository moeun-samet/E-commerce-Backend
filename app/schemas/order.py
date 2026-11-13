from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime

class OrderItemCreate(BaseModel):
    product_id: int
    quantity: int

class OrderCreate(BaseModel):
    order_type: str = "DELIVERY" # "DELIVERY", "DINE_IN", "TAKEAWAY"
    delivery_address: str
    contact_phone: str
    delivery_note: Optional[str] = None
    payment_method: str = "Cash on Delivery"
    items: List[OrderItemCreate]

class OrderItemResponse(BaseModel):
    id: int
    product_id: int
    product_name: str
    product_image: Optional[str] = None
    quantity: int
    unit_price: float
    subtotal: float

    class Config:
        from_attributes = True

class OrderResponse(BaseModel):
    id: int
    user_id: int
    order_type: str
    subtotal: float
    delivery_fee: float
    discount: float
    total_amount: float
    payment_method: str
    payment_status: str
    status: str
    delivery_address: str
    delivery_note: Optional[str] = None
    contact_phone: str
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_avatar: Optional[str] = None
    driver_plate_number: Optional[str] = None
    estimated_delivery_minutes: Optional[int] = None
    created_at: datetime
    items: List[OrderItemResponse] = []

    class Config:
        from_attributes = True

class OrderStatusUpdate(BaseModel):
    status: str # PENDING, CONFIRMED, PREPARING, OUT_FOR_DELIVERY, DELIVERED, CANCELLED
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_plate_number: Optional[str] = None
    payment_status: Optional[str] = None

class DeliveryTrackingResponse(BaseModel):
    order_id: int
    status: str
    current_step: int # 1 = Placed, 2 = Preparing, 3 = On The Way, 4 = Delivered
    status_label_khmer: str
    delivery_address: str
    delivery_note: Optional[str] = None
    contact_phone: str
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_avatar: Optional[str] = None
    driver_plate_number: Optional[str] = None
    estimated_delivery_minutes: int
    total_amount: float
    created_at: datetime
