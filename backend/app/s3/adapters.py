"""Read-only Care Compass database and append-only audit adapters for S3."""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from uuid import uuid4
from typing import Any

from psycopg.rows import dict_row

from app.database import get_db_pool
from app.s3.tools.map_tools import MapsMcpClient


class CareCompassGeoDatabase:
    """Expose fixed S3 reads only for datasets granted to the authenticated actor."""

    _entity_scopes = {"hospitals": "facilities", "medical_devices": "devices"}
    _table_scopes = {
        "technician_master": "maintenance",
        "distribution_centers": "distribution_centers",
        "resilience_alerts": "resilience",
    }

    def __init__(self, pool=None, permitted_scopes=None):
        self.pool = pool or get_db_pool()
        self.used_default_alert_radius = False
        self.permitted_scopes = frozenset(permitted_scopes or ())
        self.denied_datasets = set()

    def _has_scope(self, scope: str) -> bool:
        if scope not in self.permitted_scopes:
            self.denied_datasets.add(scope)
            return False
        return True

    def _read_entity(self, table: str, entity_id: str) -> dict[str, Any]:
        scope = self._entity_scopes.get(table)
        if scope is None:
            raise ValueError("S3 requested an unsupported entity table.")
        if not self._has_scope(scope):
            raise PermissionError("Authenticated role is not authorized for this S3 dataset.")
        if table == "hospitals":
            query = "SELECT hospital_id, hospital_name AS name, city, state AS region, latitude, longitude FROM public.hospitals WHERE hospital_id = %s"
        elif table == "medical_devices":
            # The current Care Compass schema has no device coordinates.
            query = "SELECT device_id, hospital_id, NULL::numeric AS latitude, NULL::numeric AS longitude FROM public.medical_devices WHERE device_id = %s"
        else:
            raise ValueError("S3 requested an unsupported entity table.")
        with self.pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(query, (entity_id,))
                row = cur.fetchone()
        return {"status": "SUCCESS", "found": row is not None, "data": row}

    async def get_entity(self, table: str, entity_id: str) -> dict[str, Any]:
        return await asyncio.to_thread(self._read_entity, table, entity_id)

    def _read_table(self, table: str) -> dict[str, Any]:
        scope = self._table_scopes.get(table)
        if scope is None:
            raise ValueError("S3 requested an unsupported dataset.")
        if not self._has_scope(scope):
            return {"status": "DENIED", "count": 0, "data": []}
        if table == "technician_master":
            query = """SELECT technician_id, technician_name AS name, specialization, certification,
                       availability, current_workload, latitude AS base_latitude, longitude AS base_longitude
                       FROM public.technician_master ORDER BY technician_id LIMIT 500"""
        elif table == "distribution_centers":
            query = """SELECT distribution_center_id AS dc_id, name, latitude, longitude,
                       operational_status FROM public.distribution_centers ORDER BY distribution_center_id LIMIT 500"""
        elif table == "resilience_alerts":
            query = """SELECT a.alert_id, a.alert_type AS event_type, a.severity, a.alert_status,
                       h.latitude, h.longitude
                       FROM public.resilience_alerts a
                       JOIN public.hospitals h ON h.hospital_id = a.hospital_id
                       WHERE LOWER(COALESCE(a.alert_status, '')) NOT IN ('resolved','closed','inactive')
                       ORDER BY a.alert_id LIMIT 500"""
        else:
            raise ValueError("S3 requested an unsupported dataset.")
        with self.pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(query)
                rows = cur.fetchall()
        if table == "technician_master":
            for row in rows:
                row["skills"] = [row.pop("specialization")] if row.get("specialization") else []
                row["active_status"] = str(row.pop("availability") or "").strip().lower() in {"active", "available"}
        elif table == "resilience_alerts":
            for row in rows:
                current = str(row.get("alert_status") or "").strip().lower()
                row["status"] = "ACTIVE" if current in {"active", "monitoring", "responding", "under investigation"} else "INACTIVE"
                row.pop("alert_status", None)
                if row["status"] == "ACTIVE":
                    self.used_default_alert_radius = True
        return {"status": "SUCCESS", "count": len(rows), "data": rows}

    async def query_readonly(self, table: str, filters: dict[str, Any]) -> dict[str, Any]:
        if filters:
            raise ValueError("S3 database adapter accepts only its fixed unfiltered reads.")
        return await asyncio.to_thread(self._read_table, table)


class CareCompassAuditAdapter:
    """Append the S3 result to the existing audit_log table."""

    def __init__(self, pool=None, scenario_id: str | None = None):
        self.pool = pool or get_db_pool()
        self.scenario_id = scenario_id

    def _append(self, entity_type, entity_id, action, performed_by, previous_value, new_value, case_id):
        audit_id = f"AUD-S3-{uuid4()}"
        now = datetime.now(timezone.utc)
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO public.audit_log
                       (audit_id, entity_type, entity_id, action, previous_value, new_value,
                        event_datetime_utc, performed_by, scenario_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (audit_id, entity_type, str(entity_id), action,
                     json.dumps(previous_value) if previous_value is not None else "",
                     json.dumps(new_value, default=str) if new_value is not None else "",
                    now, performed_by, self.scenario_id or ""),
                )
        return {"status": "SUCCESS", "audit_id": audit_id}

    async def append_audit(self, **kwargs):
        case_id = kwargs.get("case_id")
        if case_id:
            kwargs["new_value"] = {"case_id": case_id, "value": kwargs.get("new_value")}
        return await asyncio.to_thread(self._append, **kwargs)


def configured_maps_client() -> MapsMcpClient:
    """Use source-documented synthetic fallback unless OSRM is explicitly enabled."""
    mode = os.getenv("CARECOMPASS_S3_ROUTING_MODE", "mock").strip().lower()
    if mode != "osrm":
        mode = "mock"
    base_url = os.getenv("CARECOMPASS_S3_OSRM_BASE_URL", "https://router.project-osrm.org")
    return MapsMcpClient(mode=mode, osrm_base_url=base_url)
