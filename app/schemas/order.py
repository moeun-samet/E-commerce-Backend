from pydantic import BaseModel, Field
from typing import List, Literal, Optional
from datetime import datetime

class OrderItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=200)

class OrderCreate(BaseModel):
    order_type: Literal["DELIVERY", "DINE_IN", "TAKEAWAY"] = "DELIVERY"
    delivery_address: str
    contact_phone: str
    delivery_note: Optional[str] = None
    delivery_latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    delivery_longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    payment_method: str = "Cash on Delivery"
    promo_code: Optional[str] = None
    items: List[OrderItemCreate] = Field(min_length=1, max_length=100)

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
    delivery_latitude: Optional[float] = None
    delivery_longitude: Optional[float] = None
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_avatar: Optional[str] = None
    driver_plate_number: Optional[str] = None
    driver_accept_status: Optional[str] = None
    driver_latitude: Optional[float] = None
    driver_longitude: Optional[float] = None
    driver_location_updated_at: Optional[datetime] = None
    estimated_delivery_minutes: Optional[int] = None
    created_at: datetime
    items: List[OrderItemResponse] = []

    class Config:
        from_attributes = True

class OrderStatusUpdate(BaseModel):
    status: Literal["PENDING", "CONFIRMED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    driver_user_id: Optional[int] = Field(default=None, gt=0)
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_plate_number: Optional[str] = None
    estimated_delivery_minutes: Optional[int] = Field(default=None, ge=1, le=240)
    payment_status: Optional[Literal["PENDING", "PAID"]] = None

class DriverLocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

class DriverAssignmentOption(BaseModel):
    id: int
    full_name: Optional[str] = None
    email: str
    phone: Optional[str] = None
    avatar_url: Optional[str] = None
    active_orders: int = 0

class DeliveryTrackingResponse(BaseModel):
    order_id: int
    status: str
    current_step: int # 1 = Placed, 2 = Preparing, 3 = On The Way, 4 = Delivered
    status_label_khmer: str
    delivery_address: str
    delivery_note: Optional[str] = None
    contact_phone: str
    delivery_latitude: Optional[float] = None
    delivery_longitude: Optional[float] = None
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_avatar: Optional[str] = None
    driver_plate_number: Optional[str] = None
    driver_accept_status: Optional[str] = None
    driver_latitude: Optional[float] = None
    driver_longitude: Optional[float] = None
    driver_location_updated_at: Optional[datetime] = None
    estimated_delivery_minutes: int
    total_amount: float
    created_at: datetime
