from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.database import engine, Base, SessionLocal
from app.routers import (
    auth_router,
    products_router,
    orders_router,
    uploads_router,
    categories_router,
    branches_router
)
from app.services.seed_data import migrate_and_seed

# Automatically create missing tables in Neon PostgreSQL
Base.metadata.create_all(bind=engine)

# Run migrations and seed data
try:
    with SessionLocal() as db:
        migrate_and_seed(db)
except Exception as e:
    print(f"[Warning] Migration / seeding warning: {e}")

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Enterprise POS & Delivery REST API with Neon PostgreSQL, Cloudinary, and Google Auth.",
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(products_router, prefix=settings.API_V1_STR)
app.include_router(orders_router, prefix=settings.API_V1_STR)
app.include_router(uploads_router, prefix=settings.API_V1_STR)
app.include_router(categories_router, prefix=settings.API_V1_STR)
app.include_router(branches_router, prefix=settings.API_V1_STR)

@app.get("/")
def root():
    return {
        "project": "Omni Delivery & POS Ecosystem API",
        "database": "Neon Cloud PostgreSQL",
        "cloud_storage": "Cloudinary",
        "auth": "Google OAuth 2.0 & Admin JWT",
        "docs": "/docs",
        "status": "Online"
    }
