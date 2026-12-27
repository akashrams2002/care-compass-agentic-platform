"""
Care Compass - Test Fixtures and Synthetic Data
Provides deterministic test environments populated with synthetic healthcare and GIS records.
"""

import pytest
from app.s3.tools.db_tools import PostgresMcpClient
from app.s3.tools.map_tools import MapsMcpClient
from app.s3.tools.audit_tools import AuditMcpClient
from app.s3.models.shared_state import CaseState, CaseMeta, EntityRefs


@pytest.fixture
def mock_db() -> PostgresMcpClient:
    db = PostgresMcpClient()

    # Seed Hospitals
    hospitals = [
        {
            "hospital_id": "HOSP0035",
            "name": "Tucson Medical Center",
            "latitude": 32.2226,
            "longitude": -110.9747,
            "city": "Tucson",
            "region": "AZ-South",
        },
        {
            "hospital_id": "HOSP0012",
            "name": "Banner Desert Medical Center",
            "latitude": 33.3900,
            "longitude": -111.8700,
            "city": "Mesa",
            "region": "AZ-Central",
        },
    ]
    db.seed_table("hospitals", hospitals, "hospital_id")

    # Seed Medical Devices
    devices = [
        {
            "device_id": "MED-DEV-1042",
            "model": "VENT-840",
            "hospital_id": "HOSP0035",
            "latitude": 32.2230,
            "longitude": -110.9740,
            "status": "ACTIVE",
            "assigned_patient_id": "PAT000612",
        },
        {
            "device_id": "MED-DEV-NO-COORDS",
            "model": "VENT-840",
            "hospital_id": "HOSP0035",
            "latitude": None,
            "longitude": None,
            "status": "ACTIVE",
            "assigned_patient_id": "PAT000789",
        },
        {
            "device_id": "MED-DEV-ORPHAN",
            "model": "PUMP-V2",
            "hospital_id": "HOSP_NON_EXISTENT",
            "latitude": None,
            "longitude": None,
            "status": "ACTIVE",
            "assigned_patient_id": None,
        },
    ]
    db.seed_table("medical_devices", devices, "device_id")

    # Seed Technicians
    technicians = [
        {
            "technician_id": "TECH-001",
            "name": "Alex Martinez (Local Nearby)",
            "skills": ["VENT-840", "INFUSION-V10"],
            "base_latitude": 32.2500,
            "base_longitude": -110.9500,
            "city": "Tucson",
            "active_status": True,
            "max_daily_capacity": 5,
            "current_load": 1,
        },
        {
            "technician_id": "TECH-002",
            "name": "Brian Connor (Far Phoenix)",
            "skills": ["VENT-840"],
            "base_latitude": 33.4484,
            "base_longitude": -112.0740,
            "city": "Phoenix",
            "active_status": True,
            "max_daily_capacity": 5,
            "current_load": 2,
        },
        {
            "technician_id": "TECH-003",
            "name": "Inactive Tech",
            "skills": ["VENT-840"],
            "base_latitude": 32.2200,
            "base_longitude": -110.9700,
            "city": "Tucson",
            "active_status": False,
            "max_daily_capacity": 5,
            "current_load": 0,
        },
    ]
    db.seed_table("technician_master", technicians, "technician_id")

    # Seed Resilience Alerts (e.g. Winter Storm in Tucson)
    alerts = [
        {
            "alert_id": "ALT000231",
            "event_type": "WINTER_STORM",
            "severity": "CRITICAL",
            "latitude": 32.2200,
            "longitude": -110.9700,
            "radius_km": 20.0,
            "region": "AZ-South",
            "status": "ACTIVE",
            "description": "Severe winter freeze and localized road blockages in Tucson metro.",
        }
    ]
    db.seed_table("resilience_alerts", alerts, "alert_id")

    return db


@pytest.fixture
def mock_maps() -> MapsMcpClient:
    return MapsMcpClient(mode="mock")


@pytest.fixture
def audit_client() -> AuditMcpClient:
    return AuditMcpClient()


@pytest.fixture
def sample_case_state() -> CaseState:
    return CaseState(
        meta=CaseMeta(
            case_id="CASE-2026-TEST-01",
            solution="Health Tech",
            trigger_type="device_alarm",
            scenario_id="SCN1",
        ),
        entity_refs=EntityRefs(
            device_id="MED-DEV-1042",
            hospital_id="HOSP0035",
            patient_id="PAT000612",
        ),
    )


def make_test_gemini_client():
    """Creates a GeminiFreeLlmClient backed by httpx.MockTransport for offline pytest."""
    import json
    import httpx
    from tools.llm_client import GeminiFreeLlmClient

    call_history = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        prompt_text = body["contents"][0]["parts"][0]["text"]
        call_history.append(prompt_text)
        action = "replace" if "Critical" in prompt_text else "inspect"
        payload = {
            "action": action,
            "summary": f"{action.upper()} PRIORITY: Service work order generated for medical device.",
            "clinical_justification": "Clinical risk tier and telemetry evidence justify prompt service intervention.",
            "technician_instructions": "1. Perform full diagnostic check. 2. Verify calibration and safety compliance.",
            "safety_precautions": "Adhere strictly to NFPA 99 electrical safety standards and isolate patient.",
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    client = GeminiFreeLlmClient(
        api_key="test-gemini-key",
        model_name="gemini-2.5-flash",
        transport=httpx.MockTransport(handler),
    )
    client.call_history = call_history  # type: ignore[attr-defined]
    return client
