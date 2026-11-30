import cloudinary
import cloudinary.uploader
from app.core.config import settings
from fastapi import HTTPException, status

if settings.CLOUDINARY_CLOUD_NAME and settings.CLOUDINARY_API_KEY and settings.CLOUDINARY_API_SECRET:
    cloudinary.config(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        secure=True,
    )

def upload_image_to_cloudinary(file_content, folder: str = "omni_pos_products") -> str:
    """Uploads image bytes or file to Cloudinary and returns secure URL."""
    if not settings.CLOUDINARY_CLOUD_NAME or not settings.CLOUDINARY_API_KEY or not settings.CLOUDINARY_API_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Image uploads are not configured",
        )
    try:
        response = cloudinary.uploader.upload(
            file_content,
            folder=folder,
            resource_type="image"
        )
        return response.get("secure_url")
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Image upload provider request failed",
        )
