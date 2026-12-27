from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import get_settings
from app.c1.classification.schemas import ClassificationResult


def get_classifier():
    """Build C1's existing structured Gemini classifier from host settings."""
    settings = get_settings()
    if not settings.gemini_enabled_for_local:
        raise RuntimeError("C1 classification is unavailable because Gemini is not enabled.")

    llm = ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.gemini_api_key,
    )
    return llm.with_structured_output(ClassificationResult)
