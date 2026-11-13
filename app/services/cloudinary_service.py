import cloudinary
import cloudinary.uploader
from app.core.config import settings
from fastapi import UploadFile, HTTPException

cloudinary.config(
    cloud_name=settings.CLOUDINARY_CLOUD_NAME,
    api_key=settings.CLOUDINARY_API_KEY,
    api_secret=settings.CLOUDINARY_API_SECRET,
    secure=True
)

def upload_image_to_cloudinary(file_content, folder: str = "omni_pos_products") -> str:
    """Uploads image bytes or file to Cloudinary and returns secure URL."""
    try:
        response = cloudinary.uploader.upload(
            file_content,
            folder=folder,
            resource_type="image"
        )
        return response.get("secure_url")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cloudinary upload error: {str(e)}")
