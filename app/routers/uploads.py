from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from app.services.cloudinary_service import upload_image_to_cloudinary
from app.routers.auth import require_staff
from app.models.user import User

router = APIRouter(prefix="/uploads", tags=["Cloudinary Uploads"])

@router.post("/image")
async def upload_image(
    file: UploadFile = File(...),
    current_user: User = Depends(require_staff)
):
    """
    🔒 Protected: Upload image directly to Cloudinary.
    Requires Bearer JWT Token.
    Returns the secure HTTPS URL.
    """
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file must be an image.")

    content = await file.read()
    image_url = upload_image_to_cloudinary(content, folder="omni_pos_products")
    return {"url": image_url, "filename": file.filename}
