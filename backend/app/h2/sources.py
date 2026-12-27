from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol


class MedicationEvidenceSource(Protocol):
    def retrieve_for_patient(
        self, patient_id: str
    ) -> Sequence[Mapping[str, Any]]:
        """Return source-proven medication evidence for one authorized patient."""


def get_medication_evidence_source() -> MedicationEvidenceSource | None:
    """No authoritative medication-taking source is currently configured."""
    return None
