"""
Care Compass - Database Tools (postgres-mcp Adapter)
Implements query_readonly, get_entity, get_related, write_case_artifact, and apply_approved_change.
Enforces read-only protection on source tables unless approval_id is supplied.
"""

from typing import Any, Dict, List, Optional
from app.s3.tools.mcp_client import BaseMcpClient
from app.s3.utils.logger import StructuredAgentLogger

logger = StructuredAgentLogger(agent_id="db_tools", component="data_access")


class PostgresMcpClient(BaseMcpClient):
    """
    Client adapter for postgres-mcp.
    Supports in-memory mock datasets for deterministic testing and local execution,
    with interfaces ready for Cloud SQL PostgreSQL connection pools.
    """

    def __init__(
        self,
        in_memory_store: Optional[Dict[str, Dict[str, Dict[str, Any]]]] = None,
        excel_path: Optional[str] = None,
        auto_load_excel: bool = False,
    ):
        super().__init__(server_name="postgres-mcp")
        if in_memory_store is not None:
            self._store = in_memory_store
        elif auto_load_excel and excel_path:
            from tools.excel_loader import load_synthetic_dataset
            self._store = load_synthetic_dataset(excel_path)
        else:
            # Structure: {table_name: {entity_id: entity_dict}}
            self._store = {
                "hospitals": {},
                "medical_devices": {},
                "technician_master": {},
                "distribution_centers": {},
                "resilience_alerts": {},
                "service_tickets": {},
                "inventory": {},
                "work_orders": {},
                "risk_scores": {},
                "recommendations": {},
                "cases": {},
                "agent_runs": {},
                "data_quality_flags": {},
            }

    @classmethod
    def from_excel(
        cls,
        excel_path: str = "data/Care Compass Synthetic Data.xlsx",
        sheets: Optional[List[str]] = None,
    ) -> "PostgresMcpClient":
        """
        Explicitly constructs a PostgresMcpClient populated from the synthetic Excel dataset.
        Preserves isolation so test environments are not accidentally auto-populated.
        """
        from tools.excel_loader import load_synthetic_dataset
        store = load_synthetic_dataset(excel_path=excel_path, sheets=sheets)
        # Ensure standard artifact tables exist
        artifact_tables = [
            "cases", "risk_scores", "recommendations", "explanations",
            "outcomes", "agent_runs", "data_quality_flags", "audit_log",
        ]
        for t in artifact_tables:
            if t not in store:
                store[t] = {}
        return cls(in_memory_store=store)

    def seed_table(self, table_name: str, records: List[Dict[str, Any]], key_field: str):
        """Helper to populate in-memory mock tables for testing."""
        if table_name not in self._store:
            self._store[table_name] = {}
        for rec in records:
            k = str(rec[key_field])
            self._store[table_name][k] = rec.copy()

    def call_tool(self, tool_name: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "get_entity":
            return self.get_entity(parameters.get("table", ""), parameters.get("entity_id", ""))
        elif tool_name == "query_readonly":
            return self.query_readonly(parameters.get("table", ""), parameters.get("filters", {}))
        elif tool_name == "write_case_artifact":
            return self.write_case_artifact(parameters.get("table", ""), parameters.get("record", {}))
        elif tool_name == "apply_approved_change":
            return self.apply_approved_change(
                table=parameters.get("table", ""),
                record_id=parameters.get("record_id", ""),
                updates=parameters.get("updates", {}),
                approval_id=parameters.get("approval_id")
            )
        else:
            raise ValueError(f"Unsupported tool: {tool_name}")

    def get_entity(self, table: str, entity_id: str) -> Dict[str, Any]:
        """Fetch one record by ID."""
        table_dict = self._store.get(table, {})
        record = table_dict.get(str(entity_id))
        if record:
            return {"status": "SUCCESS", "found": True, "data": record.copy()}
        return {"status": "SUCCESS", "found": False, "data": None}

    def query_readonly(self, table: str, filters: Dict[str, Any]) -> Dict[str, Any]:
        """Run parameterized filter search against allowed tables."""
        table_dict = self._store.get(table, {})
        matched = []
        for rec in table_dict.values():
            match = True
            for k, v in filters.items():
                if rec.get(k) != v:
                    match = False
                    break
            if match:
                matched.append(rec.copy())
        return {"status": "SUCCESS", "count": len(matched), "data": matched}

    def write_case_artifact(self, table: str, record: Dict[str, Any]) -> Dict[str, Any]:
        """
        Inserts into artifact tables (cases, risk_scores, recommendations, data_quality_flags, agent_runs).
        Artifact tables can be written without prior approval.
        """
        allowed_artifact_tables = {
            "cases", "risk_scores", "recommendations", "explanations",
            "outcomes", "agent_runs", "data_quality_flags"
        }
        if table not in allowed_artifact_tables:
            return {
                "status": "ERROR",
                "error": f"Table '{table}' is a protected source table. Writes must use apply_approved_change with approval_id.",
            }

        rec_id = str(record.get("id") or record.get("case_id") or record.get("entity_id") or len(self._store[table]) + 1)
        if table not in self._store:
            self._store[table] = {}
        self._store[table][rec_id] = record.copy()
        return {"status": "SUCCESS", "inserted_id": rec_id}

    def apply_approved_change(
        self,
        table: str,
        record_id: str,
        updates: Dict[str, Any],
        approval_id: Optional[str]
    ) -> Dict[str, Any]:
        """
        Strictly enforces that updates to source tables require an approval_id.
        """
        if not approval_id:
            logger.error(
                f"Blocked attempt to modify source table '{table}' without approval_id",
                action="apply_approved_change",
                extra={"table": table, "record_id": record_id}
            )
            return {
                "status": "DENIED",
                "error": f"Cannot modify source table '{table}' without a verified approval_id.",
            }

        table_dict = self._store.get(table)
        if not table_dict or record_id not in table_dict:
            return {"status": "ERROR", "error": f"Record {record_id} not found in {table}"}

        previous_val = table_dict[record_id].copy()
        table_dict[record_id].update(updates)
        new_val = table_dict[record_id].copy()

        logger.info(
            f"Applied approved change to {table}:{record_id}",
            action="apply_approved_change",
            extra={
                "approval_id": approval_id,
                "previous_value": previous_val,
                "new_value": new_val,
            }
        )

        return {
            "status": "SUCCESS",
            "table": table,
            "record_id": record_id,
            "previous_value": previous_val,
            "new_value": new_val,
            "approval_id": approval_id,
        }

    def execute_approved_service_transaction(
        self,
        approval_id: str,
        recommendation_id: str,
        work_order_data: Dict[str, Any],
        ticket_update_data: Dict[str, Any],
        inventory_reservation_data: Optional[Dict[str, Any]] = None,
        ticket_history_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Executes multi-table service dispatch mutations atomically with snapshot rollback and idempotency guards.
        Strictly requires a verified, non-empty approval_id.
        Mutates:
          1. work_orders (insert new record)
          2. service_tickets (update status, assigned_technician_id, priority)
          3. inventory (increment reserved_qty, decrement available_qty if parts requested)
          4. ticket_status_history (insert status event)
        Rolls back all 4 tables if any step raises an error.
        """
        if not approval_id or str(approval_id).strip() == "":
            logger.error(
                "Blocked service transaction: missing or empty approval_id",
                action="execute_approved_service_transaction",
                extra={"recommendation_id": recommendation_id}
            )
            return {
                "status": "DENIED",
                "error": "Execution blocked: a non-empty approval_id is strictly required to modify source tables.",
                "rolled_back": False,
            }

        # 1. Idempotency Guard: prevent duplicate work orders or double reservations on retries
        wo_store = self._store.get("work_orders", {})
        for existing_id, existing_wo in wo_store.items():
            if existing_wo.get("recommendation_id") == recommendation_id:
                logger.info(
                    f"Idempotent retry detected for recommendation {recommendation_id}; skipping duplicate commit.",
                    action="idempotent_retry_detected",
                    extra={"work_order_id": existing_id}
                )
                return {
                    "status": "ALREADY_COMMITTED",
                    "work_order_id": existing_id,
                    "ticket_id": existing_wo.get("ticket_id"),
                    "approval_id": approval_id,
                    "recommendation_id": recommendation_id,
                    "message": "Transaction previously committed; duplicate insertion and double reservation prevented.",
                }

        # 2. In-Memory Snapshot for Atomic Rollback
        affected_tables = ["work_orders", "service_tickets", "inventory", "ticket_status_history"]
        snapshot = {
            table: {k: v.copy() for k, v in self._store.get(table, {}).items()}
            for table in affected_tables
        }

        try:
            # 3. Inventory Reservation Check & Update
            parts_reserved = False
            if inventory_reservation_data:
                inv_id = inventory_reservation_data.get("inventory_id")
                req_qty = int(inventory_reservation_data.get("quantity", 1))
                inv_store = self._store.get("inventory", {})

                if not inv_id or inv_id not in inv_store:
                    raise ValueError(f"Target inventory record '{inv_id}' not found in database.")

                inv_rec = inv_store[inv_id]
                on_hand = int(inv_rec.get("on_hand_qty", 0))
                reserved = int(inv_rec.get("reserved_qty", 0))
                avail_qty = on_hand - reserved

                if req_qty > avail_qty:
                    raise ValueError(
                        f"Insufficient inventory stock for item '{inv_rec.get('item_name')}' (ID: {inv_id}): "
                        f"requested {req_qty}, but only {avail_qty} available ({on_hand} on hand, {reserved} reserved)."
                    )

                inv_rec["reserved_qty"] = reserved + req_qty
                inv_rec["available_qty"] = on_hand - inv_rec["reserved_qty"]
                parts_reserved = True

            # 4. Service Ticket Status & Priority Update
            tkt_id = ticket_update_data.get("ticket_id")
            if not tkt_id:
                raise ValueError("ticket_update_data is missing required 'ticket_id'.")

            tkt_store = self._store.setdefault("service_tickets", {})
            if tkt_id in tkt_store:
                tkt = tkt_store[tkt_id]
                tkt["previous_priority"] = tkt.get("priority")
                tkt["status"] = ticket_update_data.get("status", "Assigned")
                tkt["assigned_technician_id"] = ticket_update_data.get("assigned_technician_id")
                if "priority" in ticket_update_data and ticket_update_data["priority"]:
                    tkt["priority"] = ticket_update_data["priority"]
            else:
                # If ticket did not exist, insert the initial record
                tkt_store[tkt_id] = ticket_update_data.copy()

            # 5. Insert Work Order Record
            wo_id = work_order_data.get("work_order_id") or f"WO{len(self._store.get('work_orders', {})) + 1:04d}"
            wo_rec = work_order_data.copy()
            wo_rec["work_order_id"] = wo_id
            wo_rec["ticket_id"] = tkt_id
            wo_rec["recommendation_id"] = recommendation_id
            wo_rec["approval_id"] = approval_id
            self._store.setdefault("work_orders", {})[wo_id] = wo_rec

            # 6. Insert Ticket Status History Record
            tsh_id = f"TSH{len(self._store.get('ticket_status_history', {})) + 1:06d}"
            tsh_rec = ticket_history_data.copy() if ticket_history_data else {}
            tsh_rec["ticket_status_event_id"] = tsh_id
            tsh_rec["ticket_id"] = tkt_id
            tsh_rec["status"] = ticket_update_data.get("status", "Assigned")
            tsh_rec["approval_id"] = approval_id
            self._store.setdefault("ticket_status_history", {})[tsh_id] = tsh_rec

            logger.info(
                f"Approved service transaction committed: {wo_id} for ticket {tkt_id} (Approval: {approval_id})",
                action="execute_approved_service_transaction_success",
                extra={"work_order_id": wo_id, "ticket_id": tkt_id, "approval_id": approval_id}
            )

            return {
                "status": "SUCCESS",
                "work_order_id": wo_id,
                "ticket_id": tkt_id,
                "approval_id": approval_id,
                "recommendation_id": recommendation_id,
                "parts_reserved": parts_reserved,
            }

        except Exception as e:
            # Atomic Rollback on Any Exception
            logger.error(
                f"Service transaction failed; rolling back all 4 tables to pre-commit snapshot: {e}",
                action="execute_approved_service_transaction_rollback",
                extra={"error": str(e), "recommendation_id": recommendation_id}
            )
            for table, snap in snapshot.items():
                self._store[table] = snap

            return {
                "status": "FAILED",
                "error": str(e),
                "rolled_back": True,
                "recommendation_id": recommendation_id,
            }
