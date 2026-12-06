from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from app.services.cloudinary_service import upload_image_to_cloudinary
from app.routers.auth import require_permission
from app.models.user import User

router = APIRouter(prefix="/uploads", tags=["Cloudinary Uploads"])

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB

@router.post("/image")
async def upload_image(
    file: UploadFile = File(...),
    current_user: User = Depends(require_permission("products"))
):
    """
    🔒 Protected: Upload image directly to Cloudinary.
    Requires Bearer JWT Token.
    Returns the secure HTTPS URL.
    """
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file must be a valid JPEG, PNG, WEBP, or GIF image.",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Image file is too large. Maximum allowed size is 5 MB.",
        )
    image_url = upload_image_to_cloudinary(content, folder="omni_pos_products")
    return {"url": image_url, "filename": file.filename}
