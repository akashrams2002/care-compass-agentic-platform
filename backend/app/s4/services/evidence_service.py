
from app.s4.schemas.evidence import EvidenceRecord


class EvidenceService:
    """Collects and manages evidence records for S4."""

    @staticmethod
    def add_evidence(
        evidence_records: list[EvidenceRecord],
        new_evidence: EvidenceRecord,
    ) -> list[EvidenceRecord]:
        """Add evidence while avoiding duplicate evidence IDs."""

        if any(
            record.evidence_id == new_evidence.evidence_id
            for record in evidence_records
        ):
            return evidence_records

        evidence_records.append(new_evidence)

        return evidence_records

    @staticmethod
    def collect_recovery_evidence(
        evidence_records: list[EvidenceRecord],
        disruption_id: str,
    ) -> list[EvidenceRecord]:
        """Return evidence associated with a specific disruption."""

        return [
            evidence
            for evidence in evidence_records
            if evidence.disruption_id == disruption_id
        ]

    @staticmethod
    def validate_impact_evidence(
        impacted_entity_ids: set[str],
        evidence_records: list[EvidenceRecord],
        disruption_id: str,
    ) -> list[str]:
        """
        Identify impacted entities without supporting evidence.

        Returns a list of entity IDs for which no matching
        evidence record exists.
        """

        supported_entity_ids = {
            evidence.entity_id
            for evidence in evidence_records
            if evidence.disruption_id == disruption_id
            and evidence.entity_id is not None
        }

        return sorted(
            impacted_entity_ids - supported_entity_ids
        )
