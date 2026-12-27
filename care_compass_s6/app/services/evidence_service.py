
from typing import Any


class EvidenceService:
    """
    Evidence and citation validation service for S6.

    Validates references against the actual retrieved
    evidence sources.

    This implementation validates source identity and
    reference resolution. It does not independently prove
    that a source semantically supports every claim.
    """

    # -------------------------------------------------
    # 1. VALIDATE SOURCE STRUCTURE
    # -------------------------------------------------

    def _build_source_index(
        self,
        evidence_sources: list[dict[str, Any]],
    ) -> tuple[dict[str, dict[str, Any]], list[str]]:

        source_index = {}
        errors = []

        for source in evidence_sources:

            if not isinstance(source, dict):
                errors.append(
                    "Invalid evidence source record."
                )
                continue

            source_id = source.get("source_id")

            if not isinstance(source_id, str) or not source_id.strip():
                errors.append(
                    "Evidence source is missing a valid source ID."
                )
                continue

            if source_id in source_index:
                errors.append(
                    f"Duplicate evidence source ID: {source_id}"
                )
                continue

            source_index[source_id] = source

        return source_index, errors

    # -------------------------------------------------
    # 2. VALIDATE CITED SOURCE IDS
    # -------------------------------------------------

    def validate_citations(
        self,
        cited_source_ids: list[str],
        evidence_sources: list[dict[str, Any]],
    ) -> dict[str, Any]:

        if not isinstance(cited_source_ids, list):
            return self._failure(
                "Cited source IDs must be a list."
            )

        if not isinstance(evidence_sources, list):
            return self._failure(
                "Evidence sources must be a list."
            )

        source_index, structural_errors = (
            self._build_source_index(evidence_sources)
        )

        if structural_errors:
            return {
                "status": "invalid",
                "validated_citations": [],
                "invalid_source_ids": [],
                "validation_errors": structural_errors,
            }

        validated_citations = []
        invalid_source_ids = []
        seen_ids = set()

        for source_id in cited_source_ids:

            if not isinstance(source_id, str) or not source_id.strip():
                invalid_source_ids.append(str(source_id))
                continue

            if source_id in seen_ids:
                continue

            seen_ids.add(source_id)

            source = source_index.get(source_id)

            if source is None:
                invalid_source_ids.append(source_id)
                continue

            validated_citations.append({
                "source_id": source_id,
                "source_type": source.get("source_type"),
                "source_name": source.get("source_name"),
                "record_id": source.get("record_id"),
                "description": source.get("description"),
                "reference": source.get("reference"),
                "retrieved_at": source.get("retrieved_at"),
            })

        if invalid_source_ids:
            status = "invalid"
        elif not cited_source_ids:
            status = "no_citations"
        else:
            status = "valid"

        return {
            "status": status,
            "validated_citations": validated_citations,
            "invalid_source_ids": invalid_source_ids,
            "validation_errors": [],
        }

    # -------------------------------------------------
    # 3. VALIDATE SYNTHESIS EVIDENCE
    # -------------------------------------------------

    def validate_synthesis(
        self,
        synthesis: dict[str, Any],
        evidence_sources: list[dict[str, Any]],
    ) -> dict[str, Any]:

        if not isinstance(synthesis, dict):
            return self._failure(
                "Synthesis output must be a dictionary."
            )

        cited_source_ids = synthesis.get(
            "evidence_source_ids",
            [],
        )

        result = self.validate_citations(
            cited_source_ids=cited_source_ids,
            evidence_sources=evidence_sources,
        )

        if result["status"] == "invalid":
            return {
                **result,
                "evidence_validation_status": "failed",
                "evidence_validation_errors": (
                    result["validation_errors"]
                    + [
                        f"Invalid evidence reference: {source_id}"
                        for source_id in result["invalid_source_ids"]
                    ]
                ),
            }

        return {
            **result,
            "evidence_validation_status": (
                "passed"
                if result["status"] == "valid"
                else "no_evidence"
            ),
            "evidence_validation_errors": [],
        }

    # -------------------------------------------------
    # 4. BUILD FINAL EVIDENCE REFERENCES
    # -------------------------------------------------

    def build_evidence_references(
        self,
        validated_citations: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:

        references = []

        for citation in validated_citations:

            references.append({
                "source_id": citation["source_id"],
                "source_type": citation.get("source_type"),
                "source_name": citation.get("source_name"),
                "record_id": citation.get("record_id"),
                "description": citation.get("description"),
                "reference": citation.get("reference"),
            })

        return references

    # -------------------------------------------------
    # 5. FAILURE RESPONSE
    # -------------------------------------------------

    def _failure(self, message: str) -> dict[str, Any]:

        return {
            "status": "invalid",
            "validated_citations": [],
            "invalid_source_ids": [],
            "validation_errors": [message],
            "evidence_validation_status": "failed",
            "evidence_validation_errors": [message],
        }


# -----------------------------------------------------
# DEFAULT S6 EVIDENCE SERVICE
# -----------------------------------------------------

_evidence_service = EvidenceService()


def get_evidence_service() -> EvidenceService:
    """
    Returns the shared S6 evidence service instance.
    """

    return _evidence_service