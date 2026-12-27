"""H3 audit events in the existing public.audit_log table.

Audit rows record who changed what and when, using identifiers, statuses and
field names. Free text written by clinicians (objectives, task titles, notes,
reasons) is NOT copied into audit_log, because that table is readable through
broader operational views; a SHA-256 digest and length are stored instead so a
change remains provable without duplicating patient-sensitive narrative.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from typing import Any

from app.h3.permissions import actor_label


SCENARIO_ID = "H3_CARE_PLANNING"
ENTITY_PLAN = "h3_care_plan"
ENTITY_OBJECTIVE = "h3_care_plan_objective"
ENTITY_TASK = "h3_care_plan_task"
ENTITY_SUMMARY = "h3_review_summary"
PLAN_ENTITY_TYPES = (ENTITY_PLAN, ENTITY_OBJECTIVE, ENTITY_TASK)


def text_digest(value: str | None) -> dict[str, Any] | None:
    if value is None:
        return None
    return {"sha256": hashlib.sha256(value.encode("utf-8")).hexdigest(), "length": len(value)}


def write_audit(
    cursor: Any,
    actor: dict[str, Any],
    *,
    entity_type: str,
    entity_id: str,
    action: str,
    previous: dict[str, Any],
    new: dict[str, Any],
) -> str:
    audit_id = f"AUD-H3-{int(time.time() * 1000)}-{secrets.token_hex(4)}"
    cursor.execute(
        """
        INSERT INTO public.audit_log
          (audit_id,event_datetime_utc,entity_type,entity_id,action,previous_value,new_value,performed_by,scenario_id)
        VALUES (%s,NOW(),%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            audit_id,
            entity_type,
            str(entity_id),
            action,
            json.dumps(previous, separators=(",", ":"), default=str),
            json.dumps(new, separators=(",", ":"), default=str),
            actor_label(actor),
            SCENARIO_ID,
        ),
    )
    return audit_id


def load_plan_history(cursor: Any, plan_id: str, limit: int = 200) -> list[dict[str, Any]]:
    cursor.execute(
        """
        SELECT audit_id,event_datetime_utc,entity_type,action,previous_value,new_value,performed_by
        FROM public.audit_log
        WHERE scenario_id=%s AND entity_type = ANY(%s) AND entity_id=%s
        ORDER BY event_datetime_utc DESC, audit_id DESC
        LIMIT %s
        """,
        (SCENARIO_ID, list(PLAN_ENTITY_TYPES), str(plan_id), limit),
    )
    entries = []
    for row in cursor.fetchall():
        try:
            previous = json.loads(row.get("previous_value") or "{}")
            new = json.loads(row.get("new_value") or "{}")
        except (TypeError, ValueError):
            previous, new = {}, {}
        entries.append({
            "audit_id": row["audit_id"],
            "event_datetime_utc": row.get("event_datetime_utc"),
            "entity_type": row["entity_type"],
            "action": row["action"],
            "performed_by": row["performed_by"],
            "details": {"previous": previous, "new": new},
        })
    return entries
