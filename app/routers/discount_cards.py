from datetime import datetime, timedelta, timezone
from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.routers.auth import get_current_user
from app.models.discount_card import DiscountCard
from app.models.user import User
from app.schemas.discount_card import DiscountCardResponse

router = APIRouter(prefix="/discount-cards", tags=["Discount Cards"])


def ensure_starter_discount_cards(db: Session, user_id: int) -> None:
    """Grant starter personal discount cards if the user has never received any."""
    existing_count = db.query(DiscountCard).filter(DiscountCard.user_id == user_id).count()
    if existing_count > 0:
        return

    now = datetime.now(timezone.utc)
    starter_cards = [
        DiscountCard(
            user_id=user_id,
            code="WELCOME20",
            title="កាតស្វាគមន៍ បញ្ចុះតម្លៃ 20%",
            description="បញ្ចុះតម្លៃ 20% សម្រាប់ការកុម្ម៉ង់ពីគណនីផ្ទាល់ខ្លួន",
            discount_type="PERCENT",
            discount_value=20.0,
            min_order_amount=0.0,
            expires_at=now + timedelta(days=30),
        ),
        DiscountCard(
            user_id=user_id,
            code="FREESHIP",
            title="កាតដឹកជញ្ជូនឥតគិតថ្លៃ",
            description="មិនគិតថ្លៃដឹកជញ្ជូន ($1.50) សម្រាប់ការកុម្ម៉ង់",
            discount_type="FREE_SHIPPING",
            discount_value=0.0,
            min_order_amount=0.0,
            expires_at=now + timedelta(days=30),
        ),
    ]
    db.add_all(starter_cards)
    db.commit()


def grant_order_reward_card(db: Session, user_id: int, total_orders: int) -> None:
    """Reward a new personal discount card to the user's account after placing orders."""
    now = datetime.now(timezone.utc)
    if total_orders % 2 == 1:
        card = DiscountCard(
            user_id=user_id,
            code=f"LOYAL5-{total_orders}",
            title="កាតសមាជិក បញ្ចុះ $5",
            description="ទទួលបានពីការកុម្ម៉ង់! បញ្ចុះ $5 សម្រាប់ការកុម្ម៉ង់ចាប់ពី $15",
            discount_type="FIXED",
            discount_value=5.0,
            min_order_amount=15.0,
            expires_at=now + timedelta(days=30),
        )
    else:
        card = DiscountCard(
            user_id=user_id,
            code=f"VIP10-{total_orders}",
            title="កាត VIP បញ្ចុះ 10%",
            description="រង្វាន់អតិថិជនស្មោះត្រង់ បញ្ចុះតម្លៃ 10%",
            discount_type="PERCENT",
            discount_value=10.0,
            min_order_amount=5.0,
            expires_at=now + timedelta(days=30),
        )
    db.add(card)
    db.commit()


@router.get("/me", response_model=List[DiscountCardResponse])
def get_my_discount_cards(
    include_used: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ensure_starter_discount_cards(db, current_user.id)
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
