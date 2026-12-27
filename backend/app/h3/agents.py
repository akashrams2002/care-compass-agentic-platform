"""Read-only contracts between H3 and the other Care Compass agents.

Dependency direction is one-way: H3 reads from H1, H2 and H6-owned data. None
of those agents import H3, so no circular dependency exists.

* H1: H3 runs H1's *deterministic* classification for context only. It does
  not call Gemini, does not write H1 audit events, and never changes H1 output.
* H2: H3 reads H2's availability. It never requests an assessment, which would
  fail closed with HTTP 503 by design, and never invents an adherence result.
* H6: H3 reads active nurse_patient_assignment rows (written only by H6) as the
  care team and restricts task assignees to that team. It never writes them.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from app.h3.lifecycle import has_capability


log = logging.getLogger("care_compass.h3")


def h1_risk_context(cursor: Any, actor: dict[str, Any], patient_id: str, now: datetime) -> dict[str, Any]:
    if not has_capability(actor, "h1_assess"):
        return {"status": "not_permitted", "source": "H1 Patient Risk Agent",
                "message": "This role is not granted H1 risk context."}
    from app.h1.classification import assess_context
    from app.h1.context import retrieve_patient_context

    try:
        # Savepoint: an H1 failure must not abort H3's transaction.
        with cursor.connection.transaction():
            context = retrieve_patient_context(cursor, actor, patient_id, uuid4())
        result = assess_context(context, assessed_at=now)
    except HTTPException as exc:
        reason = exc.detail.get("error") if isinstance(exc.detail, dict) else "H1 context unavailable"
        return {"status": "unavailable", "source": "H1 Patient Risk Agent", "message": str(reason)}
    except Exception as exc:  # pragma: no cover - defensive; logged without data
        log.warning("H3 could not read H1 context error_type=%s", type(exc).__name__)
        return {"status": "unavailable", "source": "H1 Patient Risk Agent",
                "message": "H1 risk context could not be retrieved."}
    counts: dict[str, int] = {}
    for factor in result.factors:
        counts[factor.priority] = counts.get(factor.priority, 0) + 1
    return {
        "status": "available",
        "source": "H1 Patient Risk Agent (deterministic classification, read-only)",
        "factor_counts": counts,
        "factors": [
            {"factor_ref": f.factor_ref, "label": f.label, "priority": f.priority, "category": f.category}
            for f in result.factors[:20]
        ],
        "data_quality_warnings": result.data_quality_warnings,
        "message": "Risk signals are context for care-plan review. H3 does not change H1 classifications.",
    }


def h2_adherence_context(actor: dict[str, Any]) -> dict[str, Any]:
    if not has_capability(actor, "h2_assess"):
        return {"status": "not_permitted", "source": "H2 Adherence Agent", "assessment_available": False,
                "message": "This role is not granted H2 access."}
    from app.h2.api import get_availability

    availability = get_availability()
    return {
        "status": availability.status,
        "source": "H2 Adherence Agent",
        "assessment_available": availability.assessment_available,
        "reason_code": availability.reason_code,
        "message": availability.message,
    }


def h6_care_team_context(care_team: list[dict[str, Any]], available: bool) -> dict[str, Any]:
    if not available:
        return {"status": "not_permitted", "source": "H6 Nurse Matching and Scheduling Agent",
                "message": "Nurse-assignment records are not available to this role."}
    return {
        "status": "available",
        "source": "nurse_patient_assignment (written only by H6 after Head Nurse approval)",
        "active_assignment_count": len(care_team),
        "message": "H3 tasks may be assigned only to this care team. Assignment changes go through H6.",
    }
