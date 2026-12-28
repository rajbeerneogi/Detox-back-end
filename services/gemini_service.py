import io
import logging
import os
import time

from dotenv import load_dotenv
from google import genai
from PIL import Image

load_dotenv()

logger = logging.getLogger("detox")

API_KEY = os.getenv("GEMINI_API_KEY")
MODEL_ID = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
client = genai.Client(api_key=API_KEY) if API_KEY else None

ATTEMPTS = 3
RETRY_DELAY = 1.5  # seconds, multiplied by the attempt number

PROMPT = (
    "You are examining a photo of a water sample. Describe only what is visible. "
    "Use these ### headings: Water colour, Visual clarity, Floating particles, "
    "Visible sediment, Algae-like appearance. Then add two short sections: "
    "Limits of a photo, and Sensible next steps. "
    "Do not greet or introduce yourself. "
    "Do not say whether the water is safe or unsafe to drink. "
    "Do not guess chemical values such as pH. "
    "Use Markdown with short bullet points."
)


class GeminiNotConfigured(RuntimeError):
    """Raised when GEMINI_API_KEY is missing on the server."""


def describe_water_sample(image_bytes: bytes) -> str:
    """Takes raw image bytes and returns Gemini's visual description."""
    if client is None:
        raise GeminiNotConfigured("GEMINI_API_KEY is not set")

    image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    image.thumbnail((1280, 1280))  # smaller upload: faster and less likely to fail

    last_error = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = client.models.generate_content(
                model=MODEL_ID, contents=[image, PROMPT]
            )
            text = (response.text or "").strip()
            if not text:
                raise RuntimeError("Gemini returned an empty response")
            return text
        except Exception as exc:
            last_error = exc
            logger.warning("Gemini attempt %d/%d failed: %r", attempt, ATTEMPTS, exc)
            if attempt < ATTEMPTS:
                time.sleep(RETRY_DELAY * attempt)
    raise last_error
