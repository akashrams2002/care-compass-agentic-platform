import os
from dotenv import load_dotenv

load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

if not GOOGLE_API_KEY:
    raise ValueError(
        "GOOGLE_API_KEY not found. Check your .env file."
    )

GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-2.5-flash"
)

# Minimum confidence required before C1 selects a workflow.
CONFIDENCE_THRESHOLD = float(
    os.getenv("CONFIDENCE_THRESHOLD", "0.70")
)

if not 0.0 <= CONFIDENCE_THRESHOLD <= 1.0:
    raise ValueError(
        "CONFIDENCE_THRESHOLD must be between 0.0 and 1.0."
    )