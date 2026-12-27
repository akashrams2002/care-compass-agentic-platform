from __future__ import annotations

import json
import secrets
import time
from typing import Any

from app.h2.permissions import actor_label


SCENARIO_ID = "H2_ADHERENCE_ASSESSMENT"


def write_unavailable_attempt(
    cursor: Any,
    actor: dict[str, Any],
    reason_code: str,
) -> None:
    reason = {"reason_code": reason_code}
    cursor.execute(
        """
        INSERT INTO public.audit_log
          (audit_id,event_datetime_utc,entity_type,entity_id,action,
           previous_value,new_value,performed_by,scenario_id)
        VALUES (%s,NOW(),%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            f"AUD-H2-{int(time.time() * 1000)}-{secrets.token_hex(4)}",
            "h2_agent",
            "H2_ADHERENCE",
            "H2_ASSESSMENT_BLOCKED",
            "{}",
            json.dumps(reason, separators=(",", ":")),
            actor_label(actor),
            SCENARIO_ID,
        ),
    )

