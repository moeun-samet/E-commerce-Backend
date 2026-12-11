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


def _is_card_active(card: DiscountCard, now: datetime) -> bool:
    if card.is_used:
        return False
    if card.expires_at is None:
        return True
    exp = card.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    return exp >= now


def grant_order_reward_card(db: Session, user_id: int, total_orders: int) -> DiscountCard:
    """Reward a unique, account-bound secret discount card after placing an order (max 1 active per tier)."""
    now = datetime.now(timezone.utc)
    if total_orders % 3 == 0:
        target_type = "FREE_SHIPPING"
    elif total_orders % 2 == 1:
        target_type = "FIXED"
    else:
        target_type = "PERCENT"

    # Never stack duplicate unused cards of the same tier or exceed 3 active cards
    active_cards = [
        c
        for c in db.query(DiscountCard)
        .filter(
            DiscountCard.user_id == user_id,
            DiscountCard.is_used == False,  # noqa: E712
        )
        .order_by(DiscountCard.id.desc())
        .all()
        if _is_card_active(c, now)
    ]
    for existing in active_cards:
        if existing.discount_type == target_type:
            existing.expires_at = now + timedelta(days=30)
            db.commit()
            db.refresh(existing)
            return existing
    if len(active_cards) >= 3:
        return active_cards[0]

    secret_code = _generate_secret_card_code(user_id)
    if target_type == "FREE_SHIPPING":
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
    elif target_type == "FIXED":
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
    if include_used:
        return [
            c
            for c in cards
            if c.is_used or _is_card_active(c, now)
        ]

    # Deduplicate active unused cards: keep only newest 1 card per discount_type (max 3)
    seen_types = set()
    valid_cards = []
    redundant_ids = []
    for card in cards:
        if not _is_card_active(card, now):
            continue
        if card.discount_type in seen_types or len(valid_cards) >= 3:
            redundant_ids.append(card.id)
            continue
        seen_types.add(card.discount_type)
        valid_cards.append(card)

    if redundant_ids:
        (
            db.query(DiscountCard)
            .filter(
                DiscountCard.user_id == current_user.id,
                DiscountCard.id.in_(redundant_ids),
                DiscountCard.is_used == False,  # noqa: E712
            )
            .delete(synchronize_session=False)
        )
        db.commit()

    return valid_cards
