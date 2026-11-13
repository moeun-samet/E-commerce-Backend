from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from app.core.database import get_db
from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import Product
from app.models.user import User
from app.schemas.order import (
    OrderCreate, 
    OrderResponse, 
    OrderStatusUpdate, 
    DeliveryTrackingResponse
)
from app.routers.auth import get_current_user

router = APIRouter(prefix="/orders", tags=["Orders & Delivery Tracking"])

STATUS_STEP_MAP = {
    OrderStatus.PENDING.value: (1, "បានទទួលការកុម្ម៉ង់ (Order Placed)"),
    OrderStatus.CONFIRMED.value: (2, "ហាងបានទទួលយកការកុម្ម៉ង់ (Order Accepted)"),
    OrderStatus.PREPARING.value: (2, "ហាងកំពុងរៀបចំទំនិញ (Preparing)"),
    OrderStatus.OUT_FOR_DELIVERY.value: (3, "អ្នកដឹកកំពុងធ្វើដំណើរ (On the way)"),
    OrderStatus.DELIVERED.value: (4, "បានដឹកជញ្ជូនជោគជ័យ (Delivered)"),
    OrderStatus.CANCELLED.value: (0, "បានបោះបង់ការកុម្ម៉ង់ (Cancelled)"),
}

@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def create_order(
    order_in: OrderCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Customer places a new delivery order."""
    if not order_in.items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Order items cannot be empty")

    subtotal = 0.0
    items_to_create = []

    for item in order_in.items:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if not product:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Product ID {item.product_id} not found")
        
        item_subtotal = round(product.price * item.quantity, 2)
        subtotal += item_subtotal
        
        if product.stock is not None and product.stock >= item.quantity:
            product.stock -= item.quantity
        
        items_to_create.append(
            OrderItem(
                product_id=product.id,
                product_name=product.name,
                product_image=product.image_url,
                quantity=item.quantity,
                unit_price=product.price,
                subtotal=item_subtotal
            )
        )

    delivery_fee = 1.50 if order_in.order_type == "DELIVERY" else 0.0
    total_amount = round(subtotal + delivery_fee, 2)

    new_order = Order(
        user_id=current_user.id,
        order_type=order_in.order_type,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        discount=0.0,
        total_amount=total_amount,
        payment_method=order_in.payment_method,
        payment_status="PENDING",
        status=OrderStatus.PENDING.value,
        delivery_address=order_in.delivery_address,
        delivery_note=order_in.delivery_note,
        contact_phone=order_in.contact_phone,
        driver_name="ពិសិដ្ឋ - Piseth Express",
        driver_phone="+855 12 345 678",
        driver_plate_number="1AB-8899",
        estimated_delivery_minutes=25,
        items=items_to_create
    )

    db.add(new_order)
    db.commit()
    db.refresh(new_order)
    return new_order

@router.get("/my-orders", response_model=List[OrderResponse])
def get_my_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Customer views their order history."""
    orders = db.query(Order).filter(Order.user_id == current_user.id).order_by(Order.created_at.desc()).all()
    return orders

@router.get("/{order_id}/tracking", response_model=DeliveryTrackingResponse)
def get_delivery_tracking(order_id: int, db: Session = Depends(get_db)):
    """Public: Real-time delivery tracking endpoint for Mobile and Web."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    step, label = STATUS_STEP_MAP.get(order.status, (1, order.status))

    return DeliveryTrackingResponse(
        order_id=order.id,
        status=order.status,
        current_step=step,
        status_label_khmer=label,
        delivery_address=order.delivery_address,
        delivery_note=order.delivery_note,
        contact_phone=order.contact_phone,
        driver_name=order.driver_name,
        driver_phone=order.driver_phone,
        driver_avatar=order.driver_avatar,
        driver_plate_number=order.driver_plate_number,
        estimated_delivery_minutes=order.estimated_delivery_minutes or 25,
        total_amount=order.total_amount,
        created_at=order.created_at
    )

@router.get("/admin/all", response_model=List[OrderResponse])
def get_all_orders_admin(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / POS cashier views all orders."""
    return db.query(Order).order_by(Order.created_at.desc()).all()

@router.put("/{order_id}/status", response_model=OrderResponse)
def update_order_status(
    order_id: int,
    status_update: OrderStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / Dispatcher updates delivery status."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    order.status = status_update.status
    if status_update.driver_name:
        order.driver_name = status_update.driver_name
    if status_update.driver_phone:
        order.driver_phone = status_update.driver_phone
    if status_update.driver_plate_number:
        order.driver_plate_number = status_update.driver_plate_number
    if status_update.payment_status:
        order.payment_status = status_update.payment_status

    db.commit()
    db.refresh(order)
    return order
