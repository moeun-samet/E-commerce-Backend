from google.oauth2 import id_token
from google.auth.transport import requests
from fastapi import HTTPException, status
from app.core.config import settings

def verify_google_token(token: str) -> dict:
    """
    Verify the Google ID Token sent by Flutter or Web client.
    Returns the user's decoded Google profile info: email, name, picture, sub (google_id).
    """
    try:
        id_info = id_token.verify_oauth2_token(
            token, 
            requests.Request(), 
            settings.GOOGLE_CLIENT_ID
        )
        return {
            "email": id_info.get("email"),
            "full_name": id_info.get("name"),
            "avatar_url": id_info.get("picture"),
            "google_id": id_info.get("sub"),
        }
    except Exception as e:
        # Fallback for development/testing if token starts with "mock_"
        if token.startswith("mock_"):
            return {
                "email": "samet.test@gmail.com",
                "full_name": "Samet Moeun (Test User)",
                "avatar_url": "https://images.unsplash.com/photo-1535713875002-d1d0cf377fde?auto=format&fit=crop&w=200&q=80",
                "google_id": "google_test_123456",
            }
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Google Token Verification Failed: {str(e)}"
        )
