from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

_connect_args = (
    {"connect_timeout": 8}
    if settings.SQLALCHEMY_DATABASE_URI.startswith("postgresql")
    else {}
)

# PostgreSQL connection engine with LIFO warm-connection reuse (no per-checkout SELECT 1 RTT)
engine = create_engine(
    settings.SQLALCHEMY_DATABASE_URI,
    pool_size=10,
    max_overflow=20,
    pool_recycle=120,
    pool_pre_ping=False,
    pool_use_lifo=True,
    connect_args=_connect_args,
    echo=False,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    bind=engine,
)

Base = declarative_base()

def get_db():
    """Dependency to provide a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
