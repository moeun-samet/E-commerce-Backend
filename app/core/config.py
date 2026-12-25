from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    PROJECT_NAME: str = "Omni Delivery & POS API"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    TRUST_CLOUDFLARE_HEADERS: bool = False
    
    # JWT Authentication
    SECRET_KEY: str = "local-development-only-change-before-deploy"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 Days
    
    # Google OAuth 2.0 Web Client ID
    GOOGLE_CLIENT_ID: str = ""
    
    # Local Docker PostgreSQL by default; override through environment for deployments.
    DATABASE_URL: str = "postgresql://omni:omni_dev_password@localhost:5432/omni_pos"
    
    # Cloudinary Credentials
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""
    CLOUDINARY_URL: str = ""

    # Optional first-run administrator bootstrap. No account is created when unset.
    SEED_ADMIN_EMAIL: str = ""
    SEED_ADMIN_PASSWORD: str = ""

    # Optional Resend transactional email service
    RESEND_API_KEY: str = ""
    RESEND_FROM_EMAIL: str = "Omni Delivery <onboarding@resend.dev>"

    @model_validator(mode="after")
    def validate_production_secrets(self):
        if self.ENVIRONMENT.lower() == "production":
            if len(self.SECRET_KEY) < 32 or self.SECRET_KEY == "local-development-only-change-before-deploy":
                raise ValueError("SECRET_KEY must be at least 32 characters in production")
            if not self.DATABASE_URL:
                raise ValueError("DATABASE_URL is required in production")
        return self

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        if self.DATABASE_URL.startswith("postgres://"):
            return self.DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
        if self.DATABASE_URL.startswith("postgresql://"):
            return self.DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
        return self.DATABASE_URL

settings = Settings()
