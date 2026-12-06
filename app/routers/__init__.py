from app.routers.auth import router as auth_router
from app.routers.products import router as products_router
from app.routers.orders import router as orders_router
from app.routers.uploads import router as uploads_router
from app.routers.categories import router as categories_router
from app.routers.branches import router as branches_router
from app.routers.discount_cards import router as discount_cards_router
from app.routers.storage import router as storage_router
from app.routers.security import router as security_router

__all__ = [
    "auth_router",
    "products_router",
    "orders_router",
    "uploads_router",
    "categories_router",
    "branches_router",
    "discount_cards_router",
    "storage_router",
    "security_router"
]
