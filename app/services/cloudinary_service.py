import cloudinary
import cloudinary.uploader
from urllib.parse import urlparse
from app.core.config import settings
from fastapi import HTTPException, status


def _configure_cloudinary() -> bool:
    if (
        settings.CLOUDINARY_CLOUD_NAME
        and settings.CLOUDINARY_API_KEY
        and settings.CLOUDINARY_API_SECRET
    ):
        cloudinary.config(
            cloud_name=settings.CLOUDINARY_CLOUD_NAME,
            api_key=settings.CLOUDINARY_API_KEY,
            api_secret=settings.CLOUDINARY_API_SECRET,
            secure=True,
        )
        return True

    if settings.CLOUDINARY_URL:
        parsed = urlparse(settings.CLOUDINARY_URL.strip())
        if parsed.scheme == "cloudinary" and parsed.username and parsed.password and parsed.hostname:
            cloudinary.config(
                cloud_name=parsed.hostname,
                api_key=parsed.username,
                api_secret=parsed.password,
                secure=True,
            )
            return True
    return False


_CLOUDINARY_READY = _configure_cloudinary()


def upload_image_to_cloudinary(file_content, folder: str = "omni_pos_products") -> str:
    """Uploads image bytes or file to Cloudinary and returns secure URL."""
    if not _CLOUDINARY_READY and not _configure_cloudinary():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Image uploads are not configured",
        )
    try:
        response = cloudinary.uploader.upload(
            file_content,
            folder=folder,
            resource_type="image",
        )
        return response.get("secure_url")
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Image upload provider request failed",
        )
