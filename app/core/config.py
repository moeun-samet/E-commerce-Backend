from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    PROJECT_NAME: str = "Omni Delivery & POS API"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # JWT Authentication
    SECRET_KEY: str = "SUPER_SECRET_KEY_FOR_JWT_AUTHENTICATION_OMNI_POS_2026_SECURE"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 Days
    
    # Google OAuth 2.0 Web Client ID
    GOOGLE_CLIENT_ID: str = "643600505402-qfbt52mg2j51v9jmnam1cso3mslpnhhi.apps.googleusercontent.com"
    
    # Neon PostgreSQL Cloud Database
    DATABASE_URL: str = "postgresql://neondb_owner:npg_WQKMfo37jbAG@ep-solitary-recipe-b5pn7utj-pooler.c-7.us-east-2.aws.neon.tech/neondb?sslmode=require"
    
    # Cloudinary Credentials
    CLOUDINARY_CLOUD_NAME: str = "dedbijrpm"
    CLOUDINARY_API_KEY: str = "214689579787225"
    CLOUDINARY_API_SECRET: str = "iSMOjoiGU7zjAjCskUXELQHGU8o"
    CLOUDINARY_URL: str = "cloudinary://214689579787225:iSMOjoiGU7zjAjCskUXELQHGU8o@dedbijrpm"

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        # Ensures SQLAlchemy uses psycopg2 driver properly in Docker
        if self.DATABASE_URL.startswith("postgresql://"):
            return self.DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
        return self.DATABASE_URL

    class Config:
        case_sensitive = True

settings = Settings()
