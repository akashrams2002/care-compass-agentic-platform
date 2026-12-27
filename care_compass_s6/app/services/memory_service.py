
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4


class MemoryService:
    """
    S6 adapter for C4 Memory Service.

    Initial implementation uses in-memory storage.

    Production integration will replace this backend
    with the approved C4 / PostgreSQL interface.

    Authorization is required before storing or retrieving
    case and workflow information.
    """

    def __init__(self):
        self._records: dict[str, dict[str, Any]] = {}

    # -------------------------------------------------
    # 1. STORE MEMORY
    # -------------------------------------------------

    def store_memory(
        self,
        case_id: str,
        workflow_id: str,
        state_data: dict[str, Any],
        authorized: bool = False,
        retention_days: int = 90,
    ) -> dict[str, Any]:

        if not authorized:
            raise PermissionError(
                "Unauthorized memory storage request."
            )

        if not case_id or not case_id.strip():
            raise ValueError("Case ID is required.")

        if not workflow_id or not workflow_id.strip():
            raise ValueError("Workflow ID is required.")

        if not isinstance(state_data, dict):
            raise ValueError("State data must be a dictionary.")

        if retention_days <= 0:
            raise ValueError("Retention days must be positive.")

        now = datetime.now(timezone.utc)

        record_id = str(uuid4())

        # -------------------------------------------------
        # 2. FIND EXISTING VERSION
        # -------------------------------------------------

        existing_records = [
            record
            for record in self._records.values()
            if record["case_id"] == case_id
            and record["workflow_id"] == workflow_id
        ]

        version = len(existing_records) + 1

        # -------------------------------------------------
        # 3. CREATE MEMORY RECORD
        # -------------------------------------------------

        record = {
            "record_id": record_id,
            "case_id": case_id,
            "workflow_id": workflow_id,
            "state_data": deepcopy(state_data),
            "version": version,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "expires_at": (
                now + timedelta(days=retention_days)
            ).isoformat(),
            "retention_days": retention_days,
            "status": "active",
        }

        self._records[record_id] = record

        return {
            "status": "success",
            "record_id": record_id,
            "case_id": case_id,
            "workflow_id": workflow_id,
            "version": version,
            "created_at": record["created_at"],
            "expires_at": record["expires_at"],
        }

    # -------------------------------------------------
    # 4. RETRIEVE MEMORY
    # -------------------------------------------------

    def retrieve_memory(
        self,
        case_id: str,
        workflow_id: str,
        authorized: bool = False,
    ) -> dict[str, Any]:

        if not authorized:
            raise PermissionError(
                "Unauthorized memory retrieval request."
            )

        if not case_id or not case_id.strip():
            raise ValueError("Case ID is required.")

        if not workflow_id or not workflow_id.strip():
            raise ValueError("Workflow ID is required.")

        now = datetime.now(timezone.utc)

        matching_records = []

        # -------------------------------------------------
        # 5. MATCH EXACT CASE AND WORKFLOW
        # -------------------------------------------------

        for record in self._records.values():

            if (
                record["case_id"] != case_id
                or record["workflow_id"] != workflow_id
            ):
                continue

            expires_at = datetime.fromisoformat(
                record["expires_at"]
            )

            if now >= expires_at:
                record["status"] = "expired"
                continue

            if record["status"] != "active":
                continue

            matching_records.append(record)

        if not matching_records:
            return {
                "status": "not_found",
                "case_id": case_id,
                "workflow_id": workflow_id,
                "memory_context": {},
                "memory_references": [],
            }

        # -------------------------------------------------
        # 6. SELECT LATEST VERSION
        # -------------------------------------------------

        latest_record = max(
            matching_records,
            key=lambda record: record["version"],
        )

        return {
            "status": "success",
            "case_id": case_id,
            "workflow_id": workflow_id,
            "memory_context": deepcopy(
                latest_record["state_data"]
            ),
            "memory_references": [
                {
                    "record_id": latest_record["record_id"],
                    "version": latest_record["version"],
                    "created_at": latest_record["created_at"],
                }
            ],
        }

    # -------------------------------------------------
    # 7. GET MEMORY HISTORY
    # -------------------------------------------------

    def get_memory_history(
        self,
        case_id: str,
        workflow_id: str,
        authorized: bool = False,
    ) -> list[dict[str, Any]]:

        if not authorized:
            raise PermissionError(
                "Unauthorized memory history request."
            )

        if not case_id or not case_id.strip():
            raise ValueError("Case ID is required.")

        if not workflow_id or not workflow_id.strip():
            raise ValueError("Workflow ID is required.")

        history = []

        for record in self._records.values():

            if (
                record["case_id"] == case_id
                and record["workflow_id"] == workflow_id
            ):
                history.append({
                    "record_id": record["record_id"],
                    "version": record["version"],
                    "created_at": record["created_at"],
                    "expires_at": record["expires_at"],
                    "status": record["status"],
                })

        return sorted(
            history,
            key=lambda item: item["version"],
        )

    # -------------------------------------------------
    # 8. CLEAN EXPIRED MEMORY
    # -------------------------------------------------

    def cleanup_expired_memory(self) -> int:

        now = datetime.now(timezone.utc)

        expired_count = 0

        for record in self._records.values():

            expires_at = datetime.fromisoformat(
                record["expires_at"]
            )

            if (
                now >= expires_at
                and record["status"] == "active"
            ):
                record["status"] = "expired"
                expired_count += 1

        return expired_count


# -----------------------------------------------------
# DEFAULT S6 MEMORY SERVICE
# -----------------------------------------------------

_memory_service = MemoryService()


def get_memory_service() -> MemoryService:
    """
    Returns the shared S6 memory service instance.
    """

    return _memory_service
