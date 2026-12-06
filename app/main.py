from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from app.core.config import settings
from app.core.database import engine, Base, SessionLocal
from app.routers import (
    auth_router,
    products_router,
    orders_router,
    uploads_router,
    categories_router,
    branches_router,
    discount_cards_router,
    storage_router
)
from app.services.seed_data import migrate_and_seed

# Create missing tables before serving requests.
Base.metadata.create_all(bind=engine)

with engine.begin() as conn:
    cols = {col["name"] for col in inspect(conn).get_columns("users")}
    if "permissions" not in cols:
        conn.execute(text("ALTER TABLE users ADD COLUMN permissions TEXT"))

with SessionLocal() as db:
    migrate_and_seed(db)

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Omni POS and delivery API with authenticated real-time order events.",
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(
        {
            *(
                origin.strip()
                for origin in settings.CORS_ORIGINS.split(",")
                if origin.strip()
            ),
            "https://e-commerce-frontend-nine-lime.vercel.app",
        }
    ),
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(products_router, prefix=settings.API_V1_STR)
app.include_router(orders_router, prefix=settings.API_V1_STR)
app.include_router(uploads_router, prefix=settings.API_V1_STR)
app.include_router(categories_router, prefix=settings.API_V1_STR)
app.include_router(branches_router, prefix=settings.API_V1_STR)
app.include_router(discount_cards_router, prefix=settings.API_V1_STR)
app.include_router(storage_router, prefix=settings.API_V1_STR)

@app.get("/")
def root():
    return {
        "project": "Omni Delivery & POS Ecosystem API",
        "database": "PostgreSQL",
        "cloud_storage": "Cloudinary" if settings.CLOUDINARY_CLOUD_NAME else "Not configured",
        "auth": "Google OAuth 2.0 & Admin JWT",
        "docs": "/docs",
        "status": "Online"
    }
