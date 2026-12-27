"""C1 non-secret settings adapted to the host configuration provider."""
from app.config import get_settings

CONFIDENCE_THRESHOLD = get_settings().confidence_threshold
