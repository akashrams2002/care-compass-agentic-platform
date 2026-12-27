"""Fixed, read-only PostgreSQL adapter for trusted S4 operational inputs."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg.rows import dict_row

from app.database import get_db_pool


def location_reference(city: str | None, state: str | None, zip_code: str | None) -> str | None:
    parts = [str(value or "").strip().casefold() for value in (city, state, zip_code)]
    if not all(parts):
        return None
    return "location:" + "|".join(parts)


class CareCompassS4Repository:
    """Read only allowlisted alert, dependency and evidence source records."""

    def __init__(self, pool=None):
        self.pool = pool or get_db_pool()

    def get_alert(self, alert_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """SELECT alert_id, hospital_id, alert_type, severity, alert_status,
                              title, description, affected_city, affected_state, affected_zip,
                              start_datetime_utc, end_datetime_utc, related_shipment_id,
                              response_action, synthetic_record
                       FROM public.resilience_alerts WHERE alert_id = %s""",
                    (alert_id,),
                )
                return cur.fetchone()

    def load_dependencies(self, alert: dict[str, Any], *, include_logistics: bool, include_patients: bool) -> dict[str, list[dict[str, Any]]]:
        city = str(alert.get("affected_city") or "").strip()
        state = str(alert.get("affected_state") or "").strip()
        zip_code = str(alert.get("affected_zip") or "").strip()
        hospital_id = str(alert.get("hospital_id") or "")
        shipment_id = str(alert.get("related_shipment_id") or "")
        hospitals: list[dict[str, Any]] = []
        shipments: list[dict[str, Any]] = []
        patients: list[dict[str, Any]] = []

        with self.pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """SELECT hospital_id, city, state, zip_code, last_updated_utc
                       FROM public.hospitals
                       WHERE hospital_id = %s OR
                         (LOWER(city) = LOWER(%s) AND LOWER(state) = LOWER(%s) AND zip_code = %s)
                       ORDER BY hospital_id LIMIT 1000""",
                    (hospital_id, city, state, zip_code),
                )
                hospitals = cur.fetchall()

                if include_logistics:
                    cur.execute(
                        """SELECT shipment_id, origin_city, origin_state, origin_zip,
                                  destination_city, destination_state, destination_zip,
                                  shipment_status, estimated_delivery_utc
                           FROM public.logistics_shipments
                           WHERE shipment_id = %s OR
                             (LOWER(origin_city) = LOWER(%s) AND LOWER(origin_state) = LOWER(%s) AND origin_zip = %s) OR
                             (LOWER(destination_city) = LOWER(%s) AND LOWER(destination_state) = LOWER(%s) AND destination_zip = %s)
                           ORDER BY shipment_id LIMIT 2000""",
                        (shipment_id, city, state, zip_code, city, state, zip_code),
                    )
                    shipments = cur.fetchall()

                if include_patients:
                    hospital_ids = [row["hospital_id"] for row in hospitals]
                    shipment_ids = [row["shipment_id"] for row in shipments]
                    if hospital_ids or shipment_ids:
                        cur.execute(
                            """SELECT patient_id, hospital_id, NULL::varchar AS shipment_id,
                                      patient_id AS source_id, 'public.patients' AS source_table,
                                      synthetic_record
                               FROM public.patients WHERE hospital_id = ANY(%s)
                               UNION ALL
                               SELECT patient_id, hospital_id, shipment_id, allocation_id AS source_id,
                                      'public.shipment_patient_allocation' AS source_table,
                                      FALSE AS synthetic_record
                               FROM public.shipment_patient_allocation WHERE shipment_id = ANY(%s)
                               ORDER BY patient_id LIMIT 5000""",
                            (hospital_ids, shipment_ids),
                        )
                        patients = cur.fetchall()

        affected_ref = location_reference(city, state, zip_code)
        location_refs = {affected_ref} if affected_ref else set()
        if hospital_id:
            location_refs.add(f"hospital:{hospital_id}")
        if shipment_id:
            location_refs.add(f"shipment:{shipment_id}")

        normalized_hospitals = []
        for row in hospitals:
            refs = {f"hospital:{row['hospital_id']}"}
            own_ref = location_reference(row.get("city"), row.get("state"), row.get("zip_code"))
            if own_ref:
                refs.add(own_ref)
            normalized_hospitals.append({
                "hospital_id": row["hospital_id"],
                "location_id": next(iter(refs & location_refs), own_ref or f"hospital:{row['hospital_id']}"),
                "source_id": row["hospital_id"],
                "source_system": "Care Compass PostgreSQL",
                "last_updated_utc": row.get("last_updated_utc"),
            })

        normalized_shipments = []
        for row in shipments:
            route_refs = [
                ref for ref in (
                    location_reference(row.get("origin_city"), row.get("origin_state"), row.get("origin_zip")),
                    location_reference(row.get("destination_city"), row.get("destination_state"), row.get("destination_zip")),
                    f"shipment:{row['shipment_id']}",
                ) if ref
            ]
            normalized_shipments.append({
                "shipment_id": row["shipment_id"],
                "route_location_ids": route_refs,
                "source_id": row["shipment_id"],
                "source_system": "Care Compass PostgreSQL",
            })

        normalized_patients = [{
            "patient_id": row["patient_id"],
            "hospital_id": row.get("hospital_id"),
            "shipment_id": row.get("shipment_id"),
            "source_id": row.get("source_id"),
            "source_system": "Care Compass PostgreSQL",
            "source_table": row.get("source_table"),
            "synthetic_record": bool(row.get("synthetic_record")),
        } for row in patients]
        return {"location_references": sorted(location_refs), "hospital_records": normalized_hospitals,
                "shipment_records": normalized_shipments, "patient_dependencies": normalized_patients}

