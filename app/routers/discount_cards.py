from datetime import datetime, timedelta, timezone
import secrets
from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.discount_card import DiscountCard
from app.models.order import Order
from app.models.user import User
from app.routers.auth import get_current_user
from app.schemas.discount_card import DiscountCardResponse

router = APIRouter(prefix="/discount-cards", tags=["Discount Cards"])


def _generate_secret_card_code(user_id: int) -> str:
    token = secrets.token_hex(3).upper()
    return f"OMNI-U{user_id}-{token}"


def grant_order_reward_card(db: Session, user_id: int, total_orders: int) -> DiscountCard:
    """Reward a unique, account-bound secret discount card after placing an order."""
    now = datetime.now(timezone.utc)
    secret_code = _generate_secret_card_code(user_id)
    if total_orders % 3 == 0:
        card = DiscountCard(
            user_id=user_id,
            code=secret_code,
            title="កាតដឹកជញ្ជូនឥតគិតថ្លៃ",
            description="លេខសម្ងាត់កាតផ្ទាល់ខ្លួន • មិនគិតថ្លៃដឹកជញ្ជូន ($1.50)",
            discount_type="FREE_SHIPPING",
            discount_value=0.0,
            min_order_amount=0.0,
            expires_at=now + timedelta(days=30),
        )
    elif total_orders % 2 == 1:
        card = DiscountCard(
            user_id=user_id,
            code=secret_code,
            title="កាតសមាជិក បញ្ចុះ $5",
            description="លេខសម្ងាត់កាតផ្ទាល់ខ្លួន • បញ្ចុះ $5 (កុម្ម៉ង់ចាប់ពី $15)",
            discount_type="FIXED",
            discount_value=5.0,
            min_order_amount=15.0,
            expires_at=now + timedelta(days=30),
        )
    else:
        card = DiscountCard(
            user_id=user_id,
            code=secret_code,
            title="កាត VIP បញ្ចុះ 20%",
            description="លេខសម្ងាត់កាតផ្ទាល់ខ្លួន • បញ្ចុះតម្លៃ 20%",
            discount_type="PERCENT",
            discount_value=20.0,
            min_order_amount=0.0,
            expires_at=now + timedelta(days=30),
        )
    db.add(card)
    db.commit()
    db.refresh(card)
    return card


@router.get("/me", response_model=List[DiscountCardResponse])
def get_my_discount_cards(
    include_used: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Clean up any legacy auto-seeded starter cards if user has not placed an order yet
    user_order_count = db.query(Order).filter(Order.user_id == current_user.id).count()
    if user_order_count == 0:
        legacy_deleted = (
            db.query(DiscountCard)
            .filter(
                DiscountCard.user_id == current_user.id,
                DiscountCard.code.in_(["WELCOME20", "FREESHIP"]),
                DiscountCard.is_used == False,  # noqa: E712
            )
            .delete(synchronize_session=False)
        )
        if legacy_deleted:
            db.commit()

    query = db.query(DiscountCard).filter(DiscountCard.user_id == current_user.id)
    if not include_used:
        query = query.filter(DiscountCard.is_used == False)  # noqa: E712
    cards = query.order_by(DiscountCard.id.desc()).all()
    now = datetime.now(timezone.utc)
    valid_cards = []
    for card in cards:
        if card.expires_at is not None:
            exp = card.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                continue
        valid_cards.append(card)
    return valid_cards
