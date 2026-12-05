import requests as http_requests
from google.oauth2 import id_token
from google.auth.transport import requests
from fastapi import HTTPException, status
from app.core.config import settings

def verify_google_token(token: str) -> dict:
    """
    Verify a Google ID Token (Android/iOS/GIS) or OAuth Access Token (Flutter Web).
    Returns the user's decoded Google profile info: email, full_name, avatar_url, google_id.
    """
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google sign-in is not configured",
        )

    try:
        id_info = id_token.verify_oauth2_token(
            token, 
            requests.Request(), 
            settings.GOOGLE_CLIENT_ID
        )
        if not id_info.get("email_verified") or not id_info.get("email"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google account email is not verified",
            )
        return {
            "email": id_info.get("email"),
            "full_name": id_info.get("name"),
            "avatar_url": id_info.get("picture"),
            "google_id": id_info.get("sub"),
        }
    except HTTPException:
        raise
    except Exception:
        # Fallback for OAuth2 access tokens returned by google_sign_in_web
        try:
            token_info_res = http_requests.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"access_token": token},
                timeout=8,
            )
            if token_info_res.status_code != 200:
                raise ValueError("Invalid Google access token")
            token_info = token_info_res.json()
            aud = token_info.get("aud") or token_info.get("azp")
            if aud != settings.GOOGLE_CLIENT_ID:
                raise ValueError("Google client ID mismatch")

            user_info_res = http_requests.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token}"},
                timeout=8,
            )
            if user_info_res.status_code != 200:
                raise ValueError("Failed to fetch Google userinfo")
            profile = user_info_res.json()
            if not profile.get("email_verified") or not profile.get("email"):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Google account email is not verified",
                )
            return {
                "email": profile.get("email"),
                "full_name": profile.get("name"),
                "avatar_url": profile.get("picture"),
                "google_id": profile.get("sub"),
            }
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google token verification failed",
            )
