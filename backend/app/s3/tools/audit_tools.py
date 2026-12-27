"""
Care Compass - Audit Logging Tools (audit-mcp Adapter)
Implements append-only audit trail logging compliant with C6 Audit Agent specifications.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from app.s3.tools.mcp_client import BaseMcpClient
from app.s3.utils.logger import StructuredAgentLogger

logger = StructuredAgentLogger(agent_id="audit_mcp", component="audit_layer")


class AuditMcpClient(BaseMcpClient):
    """
    Client for audit-mcp server.
    Appends audit log records to an immutable, append-only log.
    No update or delete operations allowed.
    """

    def __init__(self):
        super().__init__(server_name="audit-mcp")
        self._audit_log: List[Dict[str, Any]] = []

    def call_tool(self, tool_name: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "append_audit":
            return self.append_audit(
                entity_type=parameters.get("entity_type", "case"),
                entity_id=parameters.get("entity_id", "unknown"),
                action=parameters.get("action", "unknown_action"),
                performed_by=parameters.get("performed_by", "system"),
                previous_value=parameters.get("previous_value"),
                new_value=parameters.get("new_value"),
                case_id=parameters.get("case_id"),
            )
        raise ValueError(f"Unknown audit-mcp tool: {tool_name}")

    def append_audit(
        self,
        entity_type: str,
        entity_id: str,
        action: str,
        performed_by: str,
        previous_value: Optional[Any] = None,
        new_value: Optional[Any] = None,
        case_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Appends a record to audit_log (entity_type, entity_id, action, previous_value, new_value, performed_by).
        """
        audit_id = f"AUD{len(self._audit_log) + 1:06d}"
        record = {
            "audit_id": audit_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "case_id": case_id,
            "entity_type": entity_type,
            "entity_id": str(entity_id),
            "action": action,
            "performed_by": performed_by,
            "previous_value": previous_value,
            "new_value": new_value,
        }
        self._audit_log.append(record)

        logger.info(
            f"Audit entry created: {audit_id} - {action} on {entity_type}:{entity_id}",
            case_id=case_id,
            action=action,
            extra={"audit_id": audit_id, "performed_by": performed_by}
        )

        return {"status": "SUCCESS", "audit_id": audit_id, "record": record}

    def get_audit_trail(self, entity_id: Optional[str] = None, case_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Query audit log records for verification."""
        results = []
        for entry in self._audit_log:
            if entity_id and str(entry.get("entity_id")) != str(entity_id):
                continue
            if case_id and entry.get("case_id") != case_id:
                continue
            results.append(entry.copy())
        return results
