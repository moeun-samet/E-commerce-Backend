import sys
import uvicorn

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

if __name__ == "__main__":
    print("=" * 60)
    print("Omni POS & Delivery FastAPI Server starting...")
    print("Database: configured PostgreSQL")
    print("Image storage: configured Cloudinary (if credentials are set)")
    print("Swagger UI Docs: http://127.0.0.1:8000/docs")
    print("=" * 60)
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
