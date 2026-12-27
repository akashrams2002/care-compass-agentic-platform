from langchain_google_genai import ChatGoogleGenerativeAI

from app.config.settings import (
    GOOGLE_API_KEY,
    GEMINI_MODEL
)

from app.classification.schemas import ClassificationResult


def get_classifier():

    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        google_api_key=GOOGLE_API_KEY
    )

    structured_llm = llm.with_structured_output(
        ClassificationResult
    )

    return structured_llm
