import json
import os
from types import SimpleNamespace
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.core.cache import cache_get, cache_set, invalidate_user_cache
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, decode_access_token, verify_password, get_password_hash
from app.models.user import User, UserRole
from app.models.order import Order
from app.models.activity_log import LoginActivityLog
from app.schemas.auth import (
    GoogleLoginRequest,
    LoginRequest,
    RegisterRequest,
    AdminLoginRequest,
    SessionOpenRequest,
    UpdateProfileRequest,
    CreateUserRequest,
    UpdateUserRequest,
    AuthResponse,
    UserResponse
)
from app.services.auth_service import verify_google_token
from app.services.location_service import (
    build_maps_url,
    check_vpn_or_hosting_ip,
    enrich_activity_log_async,
    sanitize_coordinates,
)
from app.services.telegram_security_service import (
    ban_attacker_ip,
    check_login_blocked,
    check_rate_limit,
    clear_failed_logins,
    extract_trusted_client_ip,
    record_failed_login,
    record_unauthorized_access,
    send_security_alert,
)
from typing import Optional

router = APIRouter(prefix="/auth", tags=["Authentication"])

security = HTTPBearer(auto_error=True)


def _record_jwt_tamper(request: Request, db: Session, reason: str) -> None:
    """Count repeated invalid/revoked Bearer tokens per IP and auto-ban scanners."""
    client_ip = extract_trusted_client_ip(request)
    if check_rate_limit("jwt_tamper", client_ip, max_hits=10, window_seconds=60):
        user_agent = (request.headers.get("user-agent") or "")[:160]
        ban_attacker_ip(
            client_ip,
            reason=reason,
            path=request.url.path,
            user_agent=user_agent,
            duration_seconds=86400,
            db=db,
        )


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> User:
    """Dependency to retrieve authenticated user from Bearer JWT token."""
    token = credentials.credentials
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        _record_jwt_tamper(request, db, "Repeated invalid/forged JWT Bearer tokens (10+/min)")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token is invalid or expired"
        )
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        _record_jwt_tamper(request, db, "Malformed JWT subject claim (10+/min)")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token subject is invalid",
        ) from exc
    cache_key = f"user:auth:{user_id}"
    user = cache_get(cache_key)
    if user is None:
        db_user = db.query(User).filter(User.id == user_id).first()
        if not db_user:
            _record_jwt_tamper(request, db, "Repeated JWT probing for nonexistent user IDs")
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        user = SimpleNamespace(
            id=db_user.id,
            email=db_user.email,
            full_name=db_user.full_name,
            phone=db_user.phone,
            avatar_url=db_user.avatar_url,
            role=db_user.role,
            is_active=bool(db_user.is_active),
            permissions=db_user.permissions,
            token_version=int(db_user.token_version or 1),
            created_at=db_user.created_at,
        )
        cache_set(cache_key, user, ttl_seconds=20.0)

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")
    raw_tv = payload.get("tv", 1) if isinstance(payload, dict) else 1
    token_tv = 1 if raw_tv is None else int(raw_tv)
    if token_tv != int(user.token_version or 1):
        _record_jwt_tamper(request, db, "Repeated replayed/revoked JWT session tokens (10+/min)")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or revoked. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


DEFAULT_ROLE_PERMISSIONS = {
    UserRole.CASHIER.value: {
        "pos",
        "kds",
        "dispatcher",
        "riders",
        "products",
        "categories",
        "branches",
        "customers",
        "reports",
        "analytics",
    },
    UserRole.DRIVER.value: set(),
    UserRole.CUSTOMER.value: set(),
}


def _parse_user_permissions(raw_perms) -> Optional[set]:
    """Parse per-user custom permissions when explicitly assigned."""
    if raw_perms is None:
        return None
    if isinstance(raw_perms, (list, tuple, set)):
        return {str(p).strip() for p in raw_perms if str(p).strip()}
    if isinstance(raw_perms, dict):
        return {str(k).strip() for k, v in raw_perms.items() if v and str(k).strip()}
    if isinstance(raw_perms, str):
        text = raw_perms.strip()
        if not text:
            return None
        if text.startswith("[") or text.startswith("{"):
            try:
                return _parse_user_permissions(json.loads(text))
            except Exception:
                pass
        return {p.strip() for p in text.split(",") if p.strip()}
    return None


def user_has_permission(user: User, *required_keys: str) -> bool:
    """Return True if admin or user holds any of the required module permissions."""
    if user.role == UserRole.ADMIN.value:
        return True
    custom_perms = _parse_user_permissions(getattr(user, "permissions", None))
    effective = custom_perms if custom_perms is not None else DEFAULT_ROLE_PERMISSIONS.get(user.role, set())
    expanded = set(effective)
    if "reports" in expanded:
        expanded.add("analytics")
    if "analytics" in expanded:
        expanded.add("reports")
    if "dispatcher" in expanded:
        expanded.add("riders")
    if "riders" in expanded:
        expanded.add("dispatcher")
    return any(key in expanded for key in required_keys)


def require_permission(tab_key: str):
    """Dependency requiring staff role plus a specific module permission."""
    def _dep(current_user: User = Depends(require_staff)) -> User:
        if not user_has_permission(current_user, tab_key):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission '{tab_key}' is required.",
            )
        return current_user
    return _dep


def require_any_permission(*tab_keys: str):
    """Dependency requiring staff role plus any of the listed module permissions."""
    def _dep(current_user: User = Depends(require_staff)) -> User:
        if not user_has_permission(current_user, *tab_keys):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return current_user
    return _dep

def require_staff(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role not in [UserRole.ADMIN.value, UserRole.CASHIER.value]:
        record_unauthorized_access(
            request=request,
            user=current_user,
            endpoint=request.url.path or "/staff",
            alert_title="🚨 Unauthorized Staff Endpoint Access",
            db=db,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff permission required",
        )
    return current_user

def require_admin(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != UserRole.ADMIN.value:
        record_unauthorized_access(
            request=request,
            user=current_user,
            endpoint=request.url.path or "/admin",
            alert_title="🚨 Unauthorized Admin Endpoint Access",
            db=db,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permission required",
        )
    return current_user


def require_driver(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != UserRole.DRIVER.value:
        record_unauthorized_access(
            request=request,
            user=current_user,
            endpoint=request.url.path or "/driver",
            alert_title="🚨 Unauthorized Driver Endpoint Access",
            db=db,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Driver access required",
        )
    return current_user

def ensure_active_admin_remains(db: Session, target_user: User) -> None:
    if target_user.role != UserRole.ADMIN.value or not target_user.is_active:
        return

    active_admin_count = (
        db.query(User)
        .filter(
            User.role == UserRole.ADMIN.value,
            User.is_active.is_(True),
        )
        .count()
    )
    if active_admin_count <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot deactivate or demote the last active administrator",
        )

def _extract_client_ip(http_request: Request) -> str:
    return extract_trusted_client_ip(http_request)


def _extract_telemetry(http_request: Request, telemetry=None):
    lat = getattr(telemetry, "latitude", None) if telemetry is not None else None
    lng = getattr(telemetry, "longitude", None) if telemetry is not None else None
    acc = getattr(telemetry, "location_accuracy_m", None) if telemetry is not None else None
    tz = getattr(telemetry, "device_timezone", None) if telemetry is not None else None
    off = getattr(telemetry, "device_utc_offset_mins", None) if telemetry is not None else None

    if lat is None or lng is None:
        h_lat = http_request.headers.get("x-device-lat")
        h_lng = http_request.headers.get("x-device-lng")
        if h_lat and h_lng:
            lat, lng = h_lat, h_lng
            if acc is None:
                acc = http_request.headers.get("x-device-acc")
    if not tz:
        tz = http_request.headers.get("x-device-tz")
    if off is None:
        h_off = http_request.headers.get("x-device-offset")
        if h_off is not None:
            try:
                off = int(h_off)
            except (TypeError, ValueError):
                off = None
    clean_lat, clean_lng, clean_acc = sanitize_coordinates(lat, lng, acc)
    clean_tz = (str(tz).strip()[:80] if tz else None) or None
    return clean_lat, clean_lng, clean_acc, clean_tz, off


def _record_login_activity(
    db: Session,
    http_request: Request,
    email: str,
    user: Optional[User] = None,
    login_method: str = "password",
    status_value: str = "success",
    telemetry=None,
    telegram_title: Optional[str] = None,
    telegram_details: Optional[dict] = None,
    notify_if_vpn_title: Optional[str] = None,
) -> Optional[int]:
    client_ip = _extract_client_ip(http_request)
    lat, lng, acc, device_tz, device_offset = _extract_telemetry(http_request, telemetry)
    log_id = None
    try:
        log = LoginActivityLog(
            user_id=user.id if user else None,
            email=email,
            full_name=user.full_name if user else None,
            role=user.role if user else None,
            login_method=login_method,
            ip_address=client_ip,
            user_agent=(http_request.headers.get("user-agent") or "")[:300] or None,
            status=status_value,
            latitude=lat,
            longitude=lng,
            location_accuracy_m=acc,
            location_source="GPS" if lat is not None and lng is not None else None,
            location_label=f"{lat:.5f}, {lng:.5f}" if lat is not None and lng is not None else None,
            device_timezone=device_tz,
        )
        db.add(log)
        db.commit()
        db.refresh(log)
        log_id = log.id
    except Exception:
        db.rollback()

    if log_id is not None or telegram_title or notify_if_vpn_title:
        enrich_activity_log_async(
            log_id=log_id,
            ip=client_ip,
            lat=lat,
            lng=lng,
            accuracy_m=acc,
            device_timezone=device_tz,
            device_utc_offset_mins=device_offset,
            telegram_title=telegram_title,
            telegram_details=telegram_details,
            notify_if_vpn_title=notify_if_vpn_title,
        )
    return log_id


@router.post("/login", response_model=AuthResponse)
def user_login(request: LoginRequest, http_request: Request, db: Session = Depends(get_db)):
    """Authenticate any user (customer, driver, cashier, admin) with Email and Password."""
    email_clean = request.email.strip().lower()
    client_ip = _extract_client_ip(http_request)
    user_agent = http_request.headers.get("user-agent")
    blocked_secs = check_login_blocked(client_ip, email_clean, db=db)
    if blocked_secs:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Try again in {blocked_secs} seconds.",
        )

    user = db.query(User).filter(User.email.ilike(email_clean)).first()
    
    if not user:
        _record_login_activity(db, http_request, email_clean, None, "password", "failed", telemetry=request)
        record_failed_login(client_ip, email_clean, user_agent, "Unknown email")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    if not user.is_active:
        _record_login_activity(db, http_request, email_clean, user, "password", "blocked", telemetry=request)
        record_failed_login(client_ip, email_clean, user_agent, "Deactivated account")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or deactivated"
        )
    
    if not user.hashed_password or not verify_password(request.password, user.hashed_password):
        _record_login_activity(db, http_request, email_clean, user, "password", "failed", telemetry=request)
        record_failed_login(client_ip, email_clean, user_agent, "Wrong password")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    clear_failed_logins(client_ip, email_clean)
    is_staff_or_admin = user.role in (UserRole.ADMIN.value, UserRole.CASHIER.value, UserRole.DRIVER.value)
    alert_title = "🔐 Admin Login Detected" if user.role == UserRole.ADMIN.value else ("🔐 Staff Login Detected" if is_staff_or_admin else None)
    _record_login_activity(
        db,
        http_request,
        email_clean,
        user,
        "password",
        "success",
        telemetry=request,
        telegram_title=alert_title,
        notify_if_vpn_title="⚠️ Customer Login with VPN / Proxy Detected" if not is_staff_or_admin else None,
        telegram_details={
            "User": f"{user.full_name or user.email} ({user.email})",
            "Role": user.role,
            "IP Address": client_ip,
            "Method": "App / Password Login",
            "Device": (user_agent or "")[:120],
        },
    )
    access_token = create_access_token(subject=user.id, token_version=user.token_version or 1)
    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        user=UserResponse.model_validate(user)
    )

_BLOCKED_PROD_EMAIL_DOMAINS = (
    "example.com",
    "example.org",
    "example.net",
    "test.com",
    "invalid",
    "localhost",
)


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def user_register(request: RegisterRequest, http_request: Request, db: Session = Depends(get_db)):
    """Register a new customer account."""
    client_ip = _extract_client_ip(http_request)
    retry_secs = check_rate_limit("register", client_ip, max_hits=3, window_seconds=1800)
    if retry_secs:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many registration attempts. Please try again in {retry_secs} seconds.",
        )
    email_clean = request.email.strip().lower()
    if not email_clean or "@" not in email_clean:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid email address"
        )
    is_prod_or_render = settings.ENVIRONMENT.strip().lower() == "production" or bool(os.getenv("RENDER"))
    if is_prod_or_render:
        email_domain = email_clean.rsplit("@", 1)[-1]
        if email_domain in _BLOCKED_PROD_EMAIL_DOMAINS or email_domain.endswith((".example", ".test", ".invalid", ".local")):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please use a real email address to register"
            )
    if not request.password or len(request.password.strip()) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 6 characters"
        )
    if is_prod_or_render:
        is_vpn_ip, vpn_isp, vpn_loc = check_vpn_or_hosting_ip(client_ip)
        if is_vpn_ip:
            user_agent = (http_request.headers.get("user-agent") or "")[:160]
            auto_banned = False
            if check_rate_limit("vpn_register_block", client_ip, max_hits=2, window_seconds=900):
                ban_attacker_ip(
                    client_ip,
                    reason=f"Repeated VPN/Proxy registration attempts ({vpn_isp or 'VPN'})",
                    path=http_request.url.path,
                    user_agent=user_agent,
                    duration_seconds=86400,
                    db=db,
                )
                auto_banned = True
            send_security_alert(
                "🚫 VPN / Proxy Registration Blocked",
                {
                    "Attempted Email": email_clean,
                    "IP Address": client_ip,
                    "VPN / ISP": vpn_isp or "VPN / Hosting IP",
                    "Location": vpn_loc or None,
                    "Device": user_agent[:120] or None,
                    "Action": "403 Blocked + IP Banned 24h" if auto_banned else "403 Registration Rejected",
                },
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Registration via VPN, Proxy, or Hosting IP is not allowed. Please turn off VPN and try again. (សូមបិទ VPN ឬ Proxy មុនពេលចុះឈ្មោះគណនី។)",
            )
    
    existing = db.query(User).filter(User.email.ilike(email_clean)).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists"
        )
    
    new_user = User(
        email=email_clean,
        hashed_password=get_password_hash(request.password.strip()),
        full_name=request.full_name.strip() if request.full_name else "Omni Customer",
        phone=request.phone.strip() if request.phone else None,
        role=UserRole.CUSTOMER.value,
        is_active=True
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    _record_login_activity(
        db,
        http_request,
        email_clean,
        new_user,
        "register",
        "success",
        telemetry=request,
        telegram_title=None,
        notify_if_vpn_title="⚠️ Customer Signup with VPN / Proxy Detected",
        telegram_details={
            "User": f"{new_user.full_name} ({new_user.email})",
            "Role": new_user.role,
            "IP Address": client_ip,
            "Device": (http_request.headers.get("user-agent") or "")[:120],
        },
    )
    
    access_token = create_access_token(subject=new_user.id, token_version=new_user.token_version or 1)
    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        user=UserResponse.model_validate(new_user)
    )

@router.post("/admin-login", response_model=AuthResponse)
def admin_login(request: AdminLoginRequest, http_request: Request, db: Session = Depends(get_db)):
    """Authenticate Admin/Cashier with Email and Password."""
    email_clean = request.email.strip().lower()
    client_ip = _extract_client_ip(http_request)
    user_agent = http_request.headers.get("user-agent")
    blocked_secs = check_login_blocked(client_ip, email_clean, db=db)
    if blocked_secs:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts. Try again in {blocked_secs} seconds.",
        )

    user = db.query(User).filter(User.email.ilike(email_clean)).first()
    
    if not user:
        _record_login_activity(db, http_request, email_clean, None, "password", "failed", telemetry=request)
        record_failed_login(client_ip, email_clean, user_agent, "Admin Portal unknown email")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    # Check if user has permission to access POS / Driver Web Portal
    if user.role not in [UserRole.ADMIN.value, UserRole.CASHIER.value, UserRole.DRIVER.value]:
        _record_login_activity(db, http_request, email_clean, user, "password", "blocked", telemetry=request)
        record_failed_login(client_ip, email_clean, user_agent, "Unauthorized customer tried Admin Portal")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Account is not authorized for Staff / Driver Portal."
        )
    
    if not user.is_active:
        _record_login_activity(db, http_request, email_clean, user, "password", "blocked", telemetry=request)
        record_failed_login(client_ip, email_clean, user_agent, "Deactivated staff account")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended or deactivated"
        )
    
    # Verify password
    if not user.hashed_password or not verify_password(request.password, user.hashed_password):
        _record_login_activity(db, http_request, email_clean, user, "password", "failed", telemetry=request)
        record_failed_login(client_ip, email_clean, user_agent, "Admin Portal wrong password")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )
    
    clear_failed_logins(client_ip, email_clean)
    alert_title = "🔐 Admin Login Detected" if user.role == UserRole.ADMIN.value else "🔐 Staff Login Detected"
    _record_login_activity(
        db,
        http_request,
        email_clean,
        user,
        "password",
        "success",
        telemetry=request,
        telegram_title=alert_title,
        telegram_details={
            "User": f"{user.full_name or user.email} ({user.email})",
            "Role": user.role,
            "IP Address": client_ip,
            "Method": "Web Admin Portal",
            "Device": (user_agent or "")[:120],
        },
    )
    access_token = create_access_token(subject=user.id, token_version=user.token_version or 1)
    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        user=UserResponse.from_orm(user)
    )

@router.post("/google", response_model=AuthResponse)
def login_with_google(request: GoogleLoginRequest, http_request: Request, db: Session = Depends(get_db)):
    """Authenticate with Google ID Token."""
    client_ip = _extract_client_ip(http_request)
    retry_secs = check_rate_limit("google_login", client_ip, max_hits=15, window_seconds=300)
    if retry_secs:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts. Please try again in {retry_secs} seconds.",
        )
    profile = verify_google_token(request.id_token)
    email = profile["email"].strip().lower()
    
    user = db.query(User).filter(User.email == email).first()
    if not user:
        # Default new Google signups to ADMIN if omni.com or customer
        user = User(
            email=email,
            full_name=profile.get("full_name"),
            avatar_url=profile.get("avatar_url"),
            google_id=profile.get("google_id"),
            role=UserRole.CUSTOMER.value,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is deactivated",
            )
        if profile.get("avatar_url"):
            user.avatar_url = profile["avatar_url"]
        if profile.get("full_name"):
            user.full_name = profile["full_name"]
        if profile.get("google_id") and not user.google_id:
            user.google_id = profile["google_id"]
        db.commit()
        db.refresh(user)
        
    is_staff_or_admin = user.role in (UserRole.ADMIN.value, UserRole.CASHIER.value, UserRole.DRIVER.value)
    alert_title = (
        "🔐 Admin Login Detected (Google)"
        if user.role == UserRole.ADMIN.value
        else ("🔐 Staff Login Detected (Google)" if is_staff_or_admin else None)
    )
    _record_login_activity(
        db,
        http_request,
        email,
        user,
        "google",
        "success",
        telemetry=request,
        telegram_title=alert_title,
        notify_if_vpn_title="⚠️ Customer Google Login with VPN / Proxy" if not is_staff_or_admin else None,
        telegram_details={
            "User": f"{user.full_name or user.email} ({user.email})",
            "Role": user.role,
            "IP Address": _extract_client_ip(http_request),
            "Method": "Google OAuth",
            "Device": (http_request.headers.get("user-agent") or "")[:120],
        },
    )
    access_token = create_access_token(subject=user.id, token_version=user.token_version or 1)
    return AuthResponse(
        access_token=access_token,
        token_type="bearer",
        user=UserResponse.from_orm(user)
    )


@router.post("/logout")
def logout_current_session(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke all existing JWT access tokens for the current user."""
    db_user = db.query(User).filter(User.id == current_user.id).first()
    if db_user:
        db_user.token_version = (db_user.token_version or 1) + 1
        db.commit()
    invalidate_user_cache(current_user.id)
    return {"message": "Logged out and active tokens revoked."}

@router.get("/me", response_model=UserResponse)
def get_profile(current_user: User = Depends(get_current_user)):
    """🔒 Protected endpoint: Get currently logged-in user profile."""
    return UserResponse.model_validate(current_user)

@router.put("/profile", response_model=UserResponse)
def update_profile(
    profile_in: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """🔒 Protected endpoint: Update full name, avatar, phone, or password."""
    db_user = db.query(User).filter(User.id == current_user.id).first()
    if not db_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if profile_in.full_name is not None:
        db_user.full_name = profile_in.full_name
    if profile_in.phone is not None:
        db_user.phone = profile_in.phone
    if profile_in.avatar_url is not None:
        db_user.avatar_url = profile_in.avatar_url
    
    new_access_token = None
    if profile_in.new_password:
        if db_user.hashed_password:
            if not profile_in.current_password or not verify_password(profile_in.current_password, db_user.hashed_password):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Current password does not match"
                )
        db_user.hashed_password = get_password_hash(profile_in.new_password)
        db_user.token_version = (db_user.token_version or 1) + 1
        new_access_token = create_access_token(
            subject=db_user.id,
            token_version=db_user.token_version,
        )
    
    db.commit()
    db.refresh(db_user)
    invalidate_user_cache(db_user.id)
    resp = UserResponse.model_validate(db_user)
    resp.new_access_token = new_access_token
    return resp

@router.get("/users", response_model=list[UserResponse])
def list_users(
    role: Optional[str] = None,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Get all users/staff (Admin only)."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin permission required")
    query = db.query(User)
    if role and role != "ALL":
        query = query.filter(User.role == role)
    return query.order_by(User.id.desc()).all()

@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    request: CreateUserRequest,
    http_request: Request,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Create new staff or user account (Admin only)."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin permission required")
    
    email_clean = request.email.strip().lower()
    existing = db.query(User).filter(User.email.ilike(email_clean)).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    
    new_user = User(
        email=email_clean,
        full_name=request.full_name,
        phone=request.phone,
        role=request.role,
        avatar_url=request.avatar_url,
        permissions=json.dumps(request.permissions) if request.permissions is not None else None,
        hashed_password=get_password_hash(request.password) if request.password else None,
        is_active=True
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    client_ip = _extract_client_ip(http_request)
    send_security_alert(
        "🛡️ Staff / User Account Created",
        {
            "Created Account": f"{new_user.full_name or new_user.email} ({new_user.email})",
            "Role": new_user.role,
            "Created By": current_user.email,
            "IP Address": client_ip,
        },
    )
    return UserResponse.model_validate(new_user)

@router.put("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    request: UpdateUserRequest,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Update staff user info or role (Admin only)."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin permission required")
    
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if (
        target_user.role == UserRole.ADMIN.value
        and target_user.is_active
        and (
            (request.role is not None and request.role != UserRole.ADMIN.value)
            or request.is_active is False
        )
    ):
        ensure_active_admin_remains(db, target_user)
    
    if request.full_name is not None:
        target_user.full_name = request.full_name
    if request.phone is not None:
        target_user.phone = request.phone
    revoke_sessions = False
    if request.role is not None and request.role != target_user.role:
        target_user.role = request.role
        revoke_sessions = True
    if request.is_active is not None:
        if not request.is_active and target_user.is_active:
            revoke_sessions = True
        target_user.is_active = request.is_active
    if request.avatar_url is not None:
        target_user.avatar_url = request.avatar_url
    if request.permissions is not None:
        new_perms = _parse_user_permissions(request.permissions)
        old_perms = _parse_user_permissions(target_user.permissions)
        if new_perms != old_perms:
            revoke_sessions = True
        target_user.permissions = json.dumps(request.permissions)
    if request.password:
        target_user.hashed_password = get_password_hash(request.password)
        revoke_sessions = True
    if revoke_sessions:
        target_user.token_version = (target_user.token_version or 1) + 1
        
    db.commit()
    db.refresh(target_user)
    invalidate_user_cache(target_user.id)
    send_security_alert(
        "🛡️ Staff Account / Permissions Updated",
        {
            "Target User": target_user.email,
            "Role": target_user.role,
            "Updated By": current_user.email,
        },
    )
    return UserResponse.from_orm(target_user)

@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    """🔒 Protected: Delete or deactivate staff/user (Admin only)."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin permission required")
    
    if current_user.id == user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own admin account")
    
    target_user = db.query(User).filter(User.id == user_id).first()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    
    deleted_email = target_user.email
    from app.services.backup_restore_service import protect_or_archive_delete

    auto_reloaded = protect_or_archive_delete(db, "user", target_user, current_user.email)
    if auto_reloaded:
        return {"message": f"Anti-Delete Guard active: User #{user_id} was auto-reloaded and preserved!"}

    has_orders = db.query(Order.id).filter(Order.user_id == user_id).first() is not None
    if has_orders:
        target_user.is_active = False
        target_user.token_version = int(target_user.token_version or 1) + 1
        db.commit()
        invalidate_user_cache(user_id)
        return {
            "message": f"User #{user_id} ({deleted_email}) has historical orders, so account was safely deactivated and order history preserved."
        }

    db.delete(target_user)
    db.commit()
    invalidate_user_cache(user_id)
    send_security_alert(
        "⚠️ User Account Deleted",
        {
            "Deleted Account": deleted_email,
            "Deleted By": current_user.email,
        },
    )
    return {"message": f"User #{user_id} deleted successfully"}


@router.post("/session-open")
def report_session_open(
    payload: SessionOpenRequest,
    http_request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Record when an already-signed-in user opens the App or Web Portal with live GPS telemetry."""
    client_ip = _extract_client_ip(http_request)
    has_gps = payload.latitude is not None and payload.longitude is not None

    if payload.quiet_gps_update and has_gps:
        latest_log = (
            db.query(LoginActivityLog)
            .filter(LoginActivityLog.user_id == current_user.id)
            .order_by(LoginActivityLog.id.desc())
            .first()
        )
        if latest_log is not None:
            lat, lng, acc, device_tz, device_offset = _extract_telemetry(http_request, payload)
            if lat is not None and lng is not None:
                enrich_activity_log_async(
                    log_id=latest_log.id,
                    ip=client_ip,
                    lat=lat,
                    lng=lng,
                    accuracy_m=acc,
                    device_timezone=device_tz,
                    device_utc_offset_mins=device_offset,
                )
                return {"recorded": True, "updated_log_id": latest_log.id}

    bucket_name = "session_open_gps" if has_gps else "session_open"
    if check_rate_limit(bucket_name, f"{current_user.id}:{client_ip}", max_hits=1, window_seconds=300):
        return {"recorded": False, "throttled": True}

    is_staff_or_admin = current_user.role in (UserRole.ADMIN.value, UserRole.CASHIER.value, UserRole.DRIVER.value)
    source_clean = (payload.source or "App / Web Portal").strip()[:80]
    _record_login_activity(
        db,
        http_request,
        current_user.email,
        current_user,
        "app_open",
        "success",
        telemetry=payload,
        telegram_title="📱 Staff / Admin Portal Opened" if is_staff_or_admin else None,
        notify_if_vpn_title="⚠️ App Opened with VPN / Proxy" if not is_staff_or_admin else None,
        telegram_details={
            "Opened By": f"{current_user.full_name or current_user.email} ({current_user.email})",
            "Role": current_user.role,
            "Source": source_clean,
            "IP Address": client_ip,
            "Device": (http_request.headers.get("user-agent") or "")[:120],
        },
    )
    return {"recorded": True}


@router.get("/activity-logs")
def get_login_activity_logs(
    limit: int = 150,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Admin-only endpoint: List recent login activity logs."""
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin permission required",
        )

    safe_limit = max(1, min(limit, 500))
    logs = (
        db.query(LoginActivityLog)
        .order_by(LoginActivityLog.created_at.desc(), LoginActivityLog.id.desc())
        .limit(safe_limit)
        .all()
    )
    return [
        {
            "id": log.id,
            "user_id": log.user_id,
            "email": log.email,
            "full_name": log.full_name,
            "role": log.role,
            "login_method": log.login_method,
            "ip_address": log.ip_address,
            "user_agent": log.user_agent,
            "status": log.status,
            "latitude": log.latitude,
            "longitude": log.longitude,
            "location_accuracy_m": log.location_accuracy_m,
            "location_label": log.location_label,
            "location_source": log.location_source,
            "ip_location": log.ip_location,
            "vpn_detected": bool(log.vpn_detected),
            "device_timezone": log.device_timezone,
            "maps_url": build_maps_url(log.latitude, log.longitude),
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log in logs
    ]

