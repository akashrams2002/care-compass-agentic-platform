"""Verify S5 evidence against role-scoped Care Compass PostgreSQL records."""
from __future__ import annotations

import re
from typing import Any, Callable

from app.routes.sarah_copilot import ROLE_DATASETS, _dataset_rows


class EvidenceVerificationError(ValueError):
    """Evidence did not resolve to an authorized trusted source record."""


DATASET_ID_FIELDS = {
    "nursing_workforce": "nurse_id",
    "patient_alerts": "risk_id",
    "patients": "patient_id",
    "my_care": "patient_id",
    "facilities": "hospital_id",
    "therapy": "session_id",
    "devices": "device_id",
    "device_alarms": "alarm_id",
    "maintenance": "record_id",
    "logistics": "shipment_id",
    "shipment_events": "shipment_event_id",
    "distribution_centers": "distribution_center_id",
    "suppliers": "supplier_id",
    "inventory": "inventory_id",
    "resilience": "alert_id",
}

_SOURCE_ID = re.compile(r"^care-compass:([a-z_]+):([^/:]+)$")


class CareCompassS5EvidenceVerifier:
    """Accept only the canonical evidence reference emitted by S6 retrieval."""

    def __init__(self, rows_provider: Callable[[str, str, dict[str, Any]], list[dict[str, Any]]] | None = None):
        self.rows_provider = rows_provider or _dataset_rows

    def verify(self, evidence: Any, actor: dict[str, Any]) -> None:
        source_id = getattr(evidence, "source_id", None)
        reference = getattr(evidence, "metadata", {}).get("provenance")
        match = _SOURCE_ID.fullmatch(source_id or "")
        if not match or not isinstance(reference, dict):
            raise EvidenceVerificationError("Supplied evidence is not a verifiable Care Compass record reference.")
        dataset, record_id = match.groups()
        expected_reference = f"{dataset}/{record_id}"
        expected_provenance = {
            "provider": "Care Compass PostgreSQL",
            "dataset": dataset,
            "record_id": record_id,
        }
        if (
            getattr(evidence, "source_type", None) != "care_compass_postgresql_record"
            or getattr(evidence, "metadata", {}).get("reference") != expected_reference
            or reference != expected_provenance
        ):
            raise EvidenceVerificationError("Supplied evidence provenance does not match a trusted record reference.")
        role = actor.get("role")
        allowed = ROLE_DATASETS.get(role) if isinstance(role, str) else None
        if dataset not in DATASET_ID_FIELDS or not allowed or dataset not in allowed:
            raise EvidenceVerificationError("Supplied evidence is outside the authenticated role scope.")
        if role == "Nurse" and not actor.get("nurseId"):
            raise EvidenceVerificationError("Authenticated nurse identity is required to verify evidence.")
        rows = self.rows_provider(dataset, record_id, actor)
        id_field = DATASET_ID_FIELDS[dataset]
        if not any(str(row.get(id_field, "")) == record_id for row in rows):
            raise EvidenceVerificationError("Supplied evidence reference did not resolve to an authorized record.")
