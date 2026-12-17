import json
from pydantic import BaseModel, EmailStr, field_validator
from typing import List, Literal, Optional
from datetime import datetime

StaffRole = Literal["admin", "cashier", "driver", "customer"]

class ClientTelemetryMixin(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_accuracy_m: Optional[float] = None
    device_timezone: Optional[str] = None
    device_utc_offset_mins: Optional[int] = None
    location_permission: Optional[str] = None


class GoogleLoginRequest(ClientTelemetryMixin):
    id_token: str

class LoginRequest(ClientTelemetryMixin):
    email: str
    password: str

class RegisterRequest(ClientTelemetryMixin):
    email: str
    password: str
    full_name: str
    phone: Optional[str] = None

class AdminLoginRequest(ClientTelemetryMixin):
    email: str
    password: str


class SessionOpenRequest(ClientTelemetryMixin):
    source: Optional[str] = None
    quiet_gps_update: bool = False

class UpdateProfileRequest(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    avatar_url: Optional[str] = None
    current_password: Optional[str] = None
    new_password: Optional[str] = None

class CreateUserRequest(BaseModel):
    email: str
    password: str
    full_name: Optional[str] = None
    phone: Optional[str] = None
    role: StaffRole = "cashier"
    avatar_url: Optional[str] = None
    permissions: Optional[List[str]] = None

class UpdateUserRequest(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[StaffRole] = None
    is_active: Optional[bool] = None
    password: Optional[str] = None
    avatar_url: Optional[str] = None
    permissions: Optional[List[str]] = None

class UserResponse(BaseModel):
    id: int
    email: str
    full_name: Optional[str] = None
    phone: Optional[str] = None
    avatar_url: Optional[str] = None
    role: str
    is_active: bool = True
    permissions: Optional[List[str]] = None
    created_at: Optional[datetime] = None
    new_access_token: Optional[str] = None

    @field_validator("permissions", mode="before")
    @classmethod
    def parse_permissions(cls, value):
        if value is None or isinstance(value, list):
            return value
        if isinstance(value, dict):
            return [str(k).strip() for k, v in value.items() if v and str(k).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return None
            if raw.startswith("[") or raw.startswith("{"):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        return [str(p).strip() for p in parsed if str(p).strip()]
                    if isinstance(parsed, dict):
                        return [str(k).strip() for k, v in parsed.items() if v and str(k).strip()]
                except Exception:
                    return None
            return [p.strip() for p in raw.split(",") if p.strip()]
        return None

    class Config:
        from_attributes = True

class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
