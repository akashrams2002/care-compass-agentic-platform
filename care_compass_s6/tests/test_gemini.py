
import os

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI


def main():
    load_dotenv()

    api_key = os.getenv("GOOGLE_API_KEY")
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    if not api_key or api_key == "your_google_api_key_here":
        raise ValueError("GOOGLE_API_KEY is missing from .env")

    print(f"Testing Gemini model: {model_name}")

    llm = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        temperature=0,
    )

    response = llm.invoke(
        "Reply with exactly: S6 Gemini connection successful."
    )

    print("\nGemini response:")
    print(response.content)

    print("\nGemini connection test completed.")


if __name__ == "__main__":
    main()
