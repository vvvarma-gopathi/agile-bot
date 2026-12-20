from fastapi.security import api_key
from sqlalchemy.event import api
from google import genai
from app.core.config import settings


def get_gemini_client():
    return genai.Client(
        api_key=settings.GeminiApiKey
    )