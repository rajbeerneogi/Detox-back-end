import io
import logging

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, UnidentifiedImageError

from services.gemini_service import GeminiNotConfigured, describe_water_sample

logger = logging.getLogger("detox")

MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB

DISCLAIMER = (
    "Photographic analysis cannot establish actual water quality or "
    "drinking-water safety. Confirm with appropriate instruments or a "
    "certified laboratory test."
)

app = FastAPI(title="Detox API")

# Allowed websites: local dev, plus the production, branch and snapshot
# addresses Vercel creates for this project.
app.add_middleware (
    CORSMiddleware,
    commit_origins["https://detox-front-end-hz46-git-main-rajbeerneogis-projects.vercel.app"],
    allow_origins=["http://localhost:5173"],
    allow_origin_regex=r"https://detox-front-end-hz46(-[a-z0-9-]+)?\.vercel\.app",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def health():
    return {"status": "ok", "service": "Detox API"}


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...)):
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Please upload an image file.")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Image is too large (max 8 MB).")

    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=400, detail="Could not read that image.")

    try:
        analysis = await run_in_threadpool(describe_water_sample, data)
    except GeminiNotConfigured:
        logger.error("GEMINI_API_KEY is not set on the server")
        raise HTTPException(status_code=503, detail="AI analysis is not configured on the server.")
    except Exception:
        # The full traceback goes to Render Logs. The user sees a short message.
        logger.exception("Gemini analysis failed")
        raise HTTPException(status_code=502, detail="AI image analysis failed. Please try again.")

    return {"status": "success", "analysis": analysis, "disclaimer": DISCLAIMER}

