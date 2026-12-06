from datetime import datetime, timedelta, timezone
from typing import Optional, Any
from jose import jwt, JWTError
import bcrypt
from app.core.config import settings

def _truncate_bcrypt_bytes(password: str) -> bytes:
    """Truncate password to bcrypt's 72-byte UTF-8 limit safely."""
    return password.encode("utf-8")[:72]


def get_password_hash(password: str) -> str:
    """Generate bcrypt hash for password."""
    pwd_bytes = _truncate_bcrypt_bytes(password)
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plain password against hashed password."""
    if not hashed_password:
        return False
    pwd_bytes = _truncate_bcrypt_bytes(plain_password)
    return bcrypt.checkpw(pwd_bytes, hashed_password.encode("utf-8"))

def create_access_token(
    subject: Any,
    expires_delta: Optional[timedelta] = None,
    token_version: int = 1,
) -> str:
    """Generate JWT Token for User Authentication."""
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode = {"exp": expire, "sub": str(subject), "tv": int(token_version)}
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt

def decode_access_token(token: str) -> Optional[dict]:
    """Decode and verify JWT Token."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
        return None
