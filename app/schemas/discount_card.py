from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class DiscountCardResponse(BaseModel):
    id: int
    code: str
    title: str
    description: Optional[str] = None
    discount_type: str
    discount_value: float
    min_order_amount: float = 0.0
    is_used: bool = False
    expires_at: Optional[datetime] = None

    class Config:
        from_attributes = True
