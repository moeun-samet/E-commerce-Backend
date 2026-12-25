import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload
from typing import List
from app.core.cache import invalidate_catalog_cache
from app.core.database import get_db, SessionLocal
from app.models.discount_card import DiscountCard
from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import Product
from app.models.user import User, UserRole
from app.routers.discount_cards import grant_order_reward_card
from app.services.google_sheets_service import schedule_auto_sync_in_background
from app.schemas.order import (
    OrderCreate, 
    OrderResponse, 
    OrderStatusUpdate, 
    DeliveryTrackingResponse,
    DriverAssignmentOption,
    DriverLocationUpdate,
)
from app.routers.auth import (
    decode_access_token,
    get_current_user,
    require_any_permission,
    require_driver,
    require_permission,
    require_staff,
    user_has_permission,
)
from app.services.email_service import send_order_confirmation_email
from app.services.realtime import realtime_hub
from app.services.telegram_security_service import check_rate_limit

router = APIRouter(prefix="/orders", tags=["Orders & Delivery Tracking"])

STATUS_STEP_MAP = {
    OrderStatus.PENDING.value: (1, "បានទទួលការកុម្ម៉ង់ (Order Placed)"),
    OrderStatus.CONFIRMED.value: (2, "ហាងបានទទួលយកការកុម្ម៉ង់ (Order Accepted)"),
    OrderStatus.PREPARING.value: (2, "ហាងកំពុងរៀបចំទំនិញ (Preparing)"),
    OrderStatus.OUT_FOR_DELIVERY.value: (3, "អ្នកដឹកកំពុងធ្វើដំណើរ (On the way)"),
    OrderStatus.DELIVERED.value: (4, "បានដឹកជញ្ជូនជោគជ័យ (Delivered)"),
    OrderStatus.CANCELLED.value: (0, "បានបោះបង់ការកុម្ម៉ង់ (Cancelled)"),
}

ALLOWED_STATUS_TRANSITIONS = {
    OrderStatus.PENDING.value: {
        OrderStatus.CONFIRMED.value,
        OrderStatus.PREPARING.value,
        OrderStatus.CANCELLED.value,
    },
    OrderStatus.CONFIRMED.value: {
        OrderStatus.PREPARING.value,
        OrderStatus.CANCELLED.value,
    },
    OrderStatus.PREPARING.value: {
        OrderStatus.OUT_FOR_DELIVERY.value,
        OrderStatus.CANCELLED.value,
    },
    OrderStatus.OUT_FOR_DELIVERY.value: {
        OrderStatus.DELIVERED.value,
    },
    OrderStatus.DELIVERED.value: set(),
    OrderStatus.CANCELLED.value: set(),
}


def _publish_order_event(order: Order, event_type: str) -> None:
    event = {
        "type": event_type,
        "data": {
            "order_id": order.id,
            "status": order.status,
            "updated_at": order.updated_at.isoformat() if order.updated_at else None,
        },
    }
    realtime_hub.publish("orders", event)
    realtime_hub.publish(f"order:{order.id}", event)
    if order.user_id:
        realtime_hub.publish(f"user:{order.user_id}", event)


async def _authenticate_websocket(websocket: WebSocket) -> User | None:
    await websocket.accept()
    try:
        message = await asyncio.wait_for(websocket.receive_json(), timeout=10)
    except WebSocketDisconnect:
        return None
    except (asyncio.TimeoutError, ValueError, KeyError, TypeError):
        await websocket.close(code=1008)
        return None

    token = message.get("token") if isinstance(message, dict) and message.get("type") == "auth" else None
    payload = decode_access_token(token) if isinstance(token, str) else None
    try:
        user_id = int(payload["sub"]) if payload else None
    except (KeyError, TypeError, ValueError):
        user_id = None

    if user_id is None:
        await websocket.close(code=1008)
        return None

    with SessionLocal() as db:
        user = db.query(User).filter(User.id == user_id).first()
        raw_tv = payload.get("tv", 1) if isinstance(payload, dict) else 1
        token_tv = 1 if raw_tv is None else int(raw_tv)
        if not user or not user.is_active or token_tv != int(user.token_version or 1):
            await websocket.close(code=1008)
            return None
        return user


async def _serve_events(websocket: WebSocket, topic: str) -> None:
    queue = await realtime_hub.subscribe(topic)
    sender = None
    try:
        await websocket.send_json({"type": "connected"})
        sender = asyncio.create_task(realtime_hub.send_events(websocket, queue))
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        if sender is not None:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
        realtime_hub.unsubscribe(topic, queue)


@router.websocket("/ws/admin")
async def admin_order_events(websocket: WebSocket):
    user = await _authenticate_websocket(websocket)
    if not user:
        return
    if not user_has_permission(user, "dispatcher", "pos", "kds"):
        await websocket.close(code=1008)
        return
    await _serve_events(websocket, "orders")


@router.websocket("/ws/my")
async def user_order_events(websocket: WebSocket):
    user = await _authenticate_websocket(websocket)
    if not user:
        return
    await _serve_events(websocket, f"user:{user.id}")


@router.websocket("/ws/{order_id}")
async def customer_order_events(websocket: WebSocket, order_id: int):
    user = await _authenticate_websocket(websocket)
    if not user:
        return
    if user.role not in [UserRole.ADMIN.value, UserRole.CASHIER.value]:
        with SessionLocal() as db:
            order = db.query(Order).filter(Order.id == order_id).first()
            if not order or order.user_id != user.id:
                await websocket.close(code=1008)
                return
    await _serve_events(websocket, f"order:{order_id}")


def _grant_reward_card_in_background(user_id: int) -> None:
    try:
        with SessionLocal() as bg_db:
            total_user_orders = bg_db.query(Order).filter(Order.user_id == user_id).count()
            grant_order_reward_card(bg_db, user_id, total_user_orders)
    except Exception:
        pass


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def create_order(
    order_in: OrderCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Customer places a new delivery order."""
    retry_secs = check_rate_limit("create_order", f"u:{current_user.id}", max_hits=10, window_seconds=300)
    if retry_secs:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many orders created. Please wait {retry_secs} seconds.",
        )
    if (order_in.delivery_latitude is None) != (
        order_in.delivery_longitude is None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Both delivery coordinates must be provided together",
        )
    if order_in.order_type != "DELIVERY" and order_in.delivery_latitude is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Delivery coordinates are only valid for delivery orders",
        )
    if not order_in.items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Order items cannot be empty")

    quantities: dict[int, int] = {}
    for item in order_in.items:
        quantities[item.product_id] = quantities.get(item.product_id, 0) + item.quantity

    products = db.query(Product).filter(Product.id.in_(quantities)).all()
    products_by_id = {product.id: product for product in products}
    missing_product_ids = set(quantities) - set(products_by_id)
    if missing_product_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product ID {min(missing_product_ids)} not found",
        )

    subtotal = 0.0
    items_to_create = []

    for item in order_in.items:
        product = products_by_id[item.product_id]
        item_subtotal = round(product.price * item.quantity, 2)
        subtotal += item_subtotal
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

    subtotal = round(subtotal, 2)

    changed_stock: dict[int, int] = {}
    for product_id, quantity in sorted(quantities.items()):
        product = products_by_id[product_id]
        if product.stock is None:
            continue
        updated_count = (
            db.query(Product)
            .filter(Product.id == product_id, Product.stock >= quantity)
            .update({Product.stock: Product.stock - quantity}, synchronize_session=False)
        )
        if not updated_count:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient stock for {product.name}",
            )
        changed_stock[product_id] = max(0, (product.stock or 0) - quantity)

    promo_code = (order_in.promo_code or "").strip().upper()
    delivery_fee = 1.50 if order_in.order_type == "DELIVERY" else 0.0
    discount = 0.0
    applied_card = None

    if promo_code:
        now = datetime.now(timezone.utc)
        candidate = (
            db.query(DiscountCard)
            .filter(
                DiscountCard.user_id == current_user.id,
                func.upper(DiscountCard.code) == promo_code,
                DiscountCard.is_used == False,  # noqa: E712
            )
            .with_for_update()
            .first()
        )
        if candidate is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="លេខសម្ងាត់កាតបញ្ចុះតម្លៃមិនត្រឹមត្រូវ ឬមិនមែនជារបស់គណនីនេះទេ។",
            )
        exp = candidate.expires_at
        if exp is not None and exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp is not None and exp < now:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="កាតបញ្ចុះតម្លៃនេះបានផុតកំណត់ហើយ។",
            )
        if subtotal < (candidate.min_order_amount or 0.0):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"ការកុម្ម៉ង់ត្រូវមានយ៉ាងតិច ${candidate.min_order_amount:.2f} ដើម្បីប្រើកាតនេះ។",
            )
        if candidate.discount_type == "FREE_SHIPPING":
            if order_in.order_type == "DELIVERY":
                delivery_fee = 0.0
                applied_card = candidate
        elif candidate.discount_type == "PERCENT":
            discount = round(subtotal * (candidate.discount_value / 100.0), 2)
            applied_card = candidate
        elif candidate.discount_type == "FIXED":
            discount = round(min(subtotal, candidate.discount_value), 2)
            applied_card = candidate

    total_amount = round(max(0.0, subtotal + delivery_fee - discount), 2)

    new_order = Order(
        user_id=current_user.id,
        order_type=order_in.order_type,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        discount=discount,
        total_amount=total_amount,
        payment_method=order_in.payment_method,
        payment_status="PENDING",
        status=OrderStatus.PENDING.value,
        delivery_address=order_in.delivery_address,
        delivery_note=order_in.delivery_note,
        contact_phone=order_in.contact_phone,
        delivery_latitude=order_in.delivery_latitude,
        delivery_longitude=order_in.delivery_longitude,
        estimated_delivery_minutes=25,
        items=items_to_create
    )

    db.add(new_order)
    if applied_card is not None:
        db.flush()
        applied_card.is_used = True
        applied_card.used_order_id = new_order.id
    db.commit()
    if current_user.role == UserRole.CUSTOMER.value:
        background_tasks.add_task(_grant_reward_card_in_background, current_user.id)
    background_tasks.add_task(
        send_order_confirmation_email,
        current_user.email,
        new_order.id,
        new_order.total_amount,
        new_order.delivery_address,
        [(it.product_name, it.quantity, it.subtotal) for it in new_order.items],
    )
    _publish_order_event(new_order, "order.created")
    if changed_stock:
        invalidate_catalog_cache()
    for product_id, remaining_stock in changed_stock.items():
        realtime_hub.publish(
            "inventory",
            {
                "type": "inventory.updated",
                "data": {"product_id": product_id, "stock": remaining_stock},
            },
        )
        realtime_hub.publish(
            "orders",
            {
                "type": "inventory.updated",
                "data": {"product_id": product_id, "stock": remaining_stock},
            },
        )
    schedule_auto_sync_in_background()
    return new_order

@router.get("/my-orders", response_model=List[OrderResponse])
def get_my_orders(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Customer views their order history."""
    orders = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.user_id == current_user.id)
        .order_by(Order.created_at.desc())
        .limit(limit)
        .all()
    )
    return orders


@router.get("/my-orders/status-summary")
def get_my_orders_status_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Lightweight status-only order list for fast background/notification polling."""
    rows = (
        db.query(Order.id, Order.status)
        .filter(Order.user_id == current_user.id)
        .order_by(Order.id.desc())
        .limit(25)
        .all()
    )
    return [{"id": row.id, "order_number": f"ORD-{row.id}", "status": row.status} for row in rows]

@router.get("/{order_id}/tracking", response_model=DeliveryTrackingResponse)
def get_delivery_tracking(
    order_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Protected: Return tracking details to the order owner or staff."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if current_user.id != order.user_id and current_user.role not in [
        UserRole.ADMIN.value,
        UserRole.CASHIER.value,
    ]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Order access denied")

    step, label = STATUS_STEP_MAP.get(order.status, (1, order.status))

    return DeliveryTrackingResponse(
        order_id=order.id,
        status=order.status,
        current_step=step,
        status_label_khmer=label,
        delivery_address=order.delivery_address,
        delivery_note=order.delivery_note,
        contact_phone=order.contact_phone,
        delivery_latitude=order.delivery_latitude,
        delivery_longitude=order.delivery_longitude,
        driver_name=order.driver_name,
        driver_phone=order.driver_phone,
        driver_avatar=order.driver_avatar,
        driver_plate_number=order.driver_plate_number,
        driver_accept_status=order.driver_accept_status,
        driver_latitude=order.driver_latitude,
        driver_longitude=order.driver_longitude,
        driver_location_updated_at=order.driver_location_updated_at,
        estimated_delivery_minutes=order.estimated_delivery_minutes or 25,
        total_amount=order.total_amount,
        created_at=order.created_at
    )

@router.get("/drivers", response_model=List[DriverAssignmentOption])
def get_active_drivers(
    current_user: User = Depends(require_any_permission("dispatcher", "riders")),
    db: Session = Depends(get_db),
):
    """Return active driver accounts for staff dispatch."""
    drivers = (
        db.query(User)
        .filter(User.role == UserRole.DRIVER.value, User.is_active.is_(True))
        .order_by(User.full_name, User.id)
        .all()
    )
    active_order_counts = dict(
        db.query(Order.driver_user_id, func.count(Order.id))
        .filter(
            Order.status == OrderStatus.OUT_FOR_DELIVERY.value,
            Order.driver_user_id.isnot(None),
        )
        .group_by(Order.driver_user_id)
        .all()
    )
    return [
        DriverAssignmentOption(
            id=driver.id,
            full_name=driver.full_name,
            email=driver.email,
            phone=driver.phone,
            avatar_url=driver.avatar_url,
            active_orders=active_order_counts.get(driver.id, 0),
        )
        for driver in drivers
    ]

@router.get("/driver/assigned", response_model=List[OrderResponse])
def get_driver_assigned_orders(
    current_user: User = Depends(require_driver),
    db: Session = Depends(get_db),
):
    if current_user.role != UserRole.DRIVER.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")
    return (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(
            Order.driver_user_id == current_user.id,
            Order.status == OrderStatus.OUT_FOR_DELIVERY.value,
        )
        .order_by(Order.updated_at.desc())
        .all()
    )

@router.post("/{order_id}/location")
def update_driver_location(
    order_id: int,
    location: DriverLocationUpdate,
    current_user: User = Depends(require_driver),
    db: Session = Depends(get_db),
):
    if current_user.role != UserRole.DRIVER.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")

    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == order_id)
        .with_for_update()
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.driver_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Order is not assigned to this driver")
    if order.status != OrderStatus.OUT_FOR_DELIVERY.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order is not currently being delivered")

    updated_at = datetime.now(timezone.utc)
    order.driver_latitude = location.latitude
    order.driver_longitude = location.longitude
    order.driver_location_updated_at = updated_at
    db.commit()
    db.refresh(order)

    event = {
        "type": "driver.location",
        "data": {
            "order_id": order.id,
            "latitude": order.driver_latitude,
            "longitude": order.driver_longitude,
            "updated_at": order.driver_location_updated_at.isoformat(),
        },
    }
    realtime_hub.publish("orders", event)
    realtime_hub.publish(f"order:{order.id}", event)
    if order.user_id:
        realtime_hub.publish(f"user:{order.user_id}", event)
    return {"order_id": order.id, "updated_at": order.driver_location_updated_at}

@router.post("/{order_id}/driver/deliver", response_model=OrderResponse)
def driver_mark_delivered(
    order_id: int,
    current_user: User = Depends(require_driver),
    db: Session = Depends(get_db),
):
    """🔒 Protected: Assigned driver marks an out-for-delivery order as DELIVERED."""
    if current_user.role != UserRole.DRIVER.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")

    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == order_id)
        .with_for_update()
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.driver_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Order is not assigned to you")
    if order.status != OrderStatus.OUT_FOR_DELIVERY.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order cannot move from {order.status} to {OrderStatus.DELIVERED.value}",
        )

    order.status = OrderStatus.DELIVERED.value
    db.commit()
    _publish_order_event(order, "order.updated")
    return order

@router.post("/{order_id}/driver/accept", response_model=OrderResponse)
def driver_accept_order(
    order_id: int,
    current_user: User = Depends(require_driver),
    db: Session = Depends(get_db),
):
    """🔒 Protected: Assigned driver accepts a delivery assignment."""
    if current_user.role != UserRole.DRIVER.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")

    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == order_id)
        .with_for_update()
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.driver_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Order is not assigned to you")
    if order.status != OrderStatus.OUT_FOR_DELIVERY.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order is not out for delivery")

    order.driver_accept_status = "ACCEPTED"
    db.commit()
    _publish_order_event(order, "order.updated")
    return order

@router.post("/{order_id}/driver/decline", response_model=OrderResponse)
def driver_decline_order(
    order_id: int,
    current_user: User = Depends(require_driver),
    db: Session = Depends(get_db),
):
    """🔒 Protected: Assigned driver declines an order so Admin can reassign."""
    if current_user.role != UserRole.DRIVER.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Driver access required")

    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == order_id)
        .with_for_update()
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.driver_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Order is not assigned to you")
    if order.status != OrderStatus.OUT_FOR_DELIVERY.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Order is not out for delivery")

    order.driver_accept_status = "DECLINED"
    order.driver_user_id = None
    order.driver_name = None
    order.driver_phone = None
    order.driver_avatar = None
    order.driver_plate_number = None
    order.driver_latitude = None
    order.driver_longitude = None
    order.driver_location_updated_at = None
    db.commit()
    _publish_order_event(order, "order.updated")
    return order

@router.get("/admin/all", response_model=List[OrderResponse])
def get_all_orders_admin(
    limit: int = Query(150, ge=1, le=500),
    current_user: User = Depends(require_any_permission("dispatcher", "pos", "kds")),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / POS cashier views recent orders."""
    return (
        db.query(Order)
        .options(selectinload(Order.items))
        .order_by(Order.created_at.desc())
        .limit(limit)
        .all()
    )

@router.put("/{order_id}/status", response_model=OrderResponse)
def update_order_status(
    order_id: int,
    status_update: OrderStatusUpdate,
    current_user: User = Depends(require_any_permission("dispatcher", "pos", "kds")),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Admin / Dispatcher updates delivery status."""
    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == order_id)
        .with_for_update()
        .first()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    previous_status = order.status
    allowed_next = set(ALLOWED_STATUS_TRANSITIONS.get(previous_status, set()))
    if previous_status == OrderStatus.PREPARING.value and order.order_type != "DELIVERY":
        allowed_next.add(OrderStatus.DELIVERED.value)
    if (
        status_update.status != previous_status
        and status_update.status not in allowed_next
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order cannot move from {previous_status} to {status_update.status}",
        )

    if status_update.driver_user_id is not None:
        if status_update.status != OrderStatus.OUT_FOR_DELIVERY.value:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="A driver can only be assigned when dispatching the order",
            )
        driver = (
            db.query(User)
            .filter(
                User.id == status_update.driver_user_id,
                User.role == UserRole.DRIVER.value,
                User.is_active.is_(True),
            )
            .first()
        )
        if not driver:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active driver not found")
        if order.driver_user_id != driver.id:
            order.driver_latitude = None
            order.driver_longitude = None
            order.driver_location_updated_at = None
            order.driver_plate_number = None
        order.driver_user_id = driver.id
        order.driver_accept_status = "PENDING"
        order.driver_name = driver.full_name or driver.email
        order.driver_phone = driver.phone
        order.driver_avatar = driver.avatar_url
    elif status_update.status == OrderStatus.OUT_FOR_DELIVERY.value and not order.driver_user_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Assign an active driver before dispatching this order",
        )

    order.status = status_update.status
    if status_update.driver_plate_number:
        order.driver_plate_number = status_update.driver_plate_number
    if status_update.estimated_delivery_minutes is not None:
        order.estimated_delivery_minutes = status_update.estimated_delivery_minutes
    if status_update.payment_status:
        order.payment_status = status_update.payment_status

    changed_stock: dict[int, int] = {}
    if (
        status_update.status == OrderStatus.CANCELLED.value
        and previous_status != OrderStatus.CANCELLED.value
    ):
        quantities: dict[int, int] = {}
        for item in order.items:
            quantities[item.product_id] = quantities.get(item.product_id, 0) + item.quantity
        for product_id, quantity in quantities.items():
            product = db.query(Product).filter(Product.id == product_id).first()
            if product and product.stock is not None:
                (
                    db.query(Product)
                    .filter(Product.id == product_id, Product.stock.isnot(None))
                    .update(
                        {Product.stock: Product.stock + quantity},
                        synchronize_session=False,
                    )
                )
                db.refresh(product, attribute_names=["stock"])
                changed_stock[product.id] = product.stock

    db.commit()
    _publish_order_event(order, "order.updated")
    if changed_stock:
        invalidate_catalog_cache()
    for product_id, remaining_stock in changed_stock.items():
        realtime_hub.publish(
            "inventory",
            {
                "type": "inventory.updated",
                "data": {"product_id": product_id, "stock": remaining_stock},
            },
        )
        realtime_hub.publish(
            "orders",
            {
                "type": "inventory.updated",
                "data": {"product_id": product_id, "stock": remaining_stock},
            },
        )
    schedule_auto_sync_in_background()
    return order
