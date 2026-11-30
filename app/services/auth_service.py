from google.oauth2 import id_token
from google.auth.transport import requests
from fastapi import HTTPException, status
from app.core.config import settings

def verify_google_token(token: str) -> dict:
    """
    Verify the Google ID Token sent by Flutter or Web client.
    Returns the user's decoded Google profile info: email, name, picture, sub (google_id).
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
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google token verification failed",
        )
