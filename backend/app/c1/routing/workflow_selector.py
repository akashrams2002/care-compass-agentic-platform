
import json
from pathlib import Path
from typing import Optional


CONFIG_PATH = (
    Path(__file__).resolve().parents[1]
    / "config"
    / "workflows.json"
)


def load_workflows() -> list[dict]:
    """Load configured Care Compass workflows."""
    with open(CONFIG_PATH, "r", encoding="utf-8") as file:
        data = json.load(file)

    return data["workflows"]


def normalize_intent(intent: str) -> str:
    """Normalize intent text for consistent matching."""
    return "_".join(intent.lower().strip().replace("-", " ").split())


def select_workflow(
    domain: str,
    intent: str
) -> Optional[dict]:
    """
    Select a workflow using the intents configured
    in workflows.json.

    The configuration file is the single source
    of truth for workflow-intent mappings.
    """

    if not intent:
        return None

    normalized_intent = normalize_intent(intent)

    workflows = load_workflows()

    for workflow in workflows:
        configured_intents = workflow.get("intents", [])

        normalized_intents = [
            normalize_intent(item)
            for item in configured_intents
        ]

        if normalized_intent in normalized_intents:
            return workflow

    return None

