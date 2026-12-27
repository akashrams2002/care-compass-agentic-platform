
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.main import S6Application
from app.models.schemas import QueryType
from app.services.authorization_service import AuthorizationService


# =====================================================
# PROJECT PATHS
# =====================================================

S6_PROJECT_DIR = Path(__file__).resolve().parents[1]

C2_PROJECT_DIR = S6_PROJECT_DIR.parent / "care_compass_c2"

C2_INPUT_DIR = C2_PROJECT_DIR / "input"

C2_RESULT_DIR = (
    C2_PROJECT_DIR / "output" / "s6_integration"
)


# =====================================================
# FIVE SCENARIO DEFINITIONS
# =====================================================

SCENARIOS = [
    {
        "scenario": "SCN1",
        "name": "Storm Disruption",
        "handoff": "c1_handoff_SCN1_backup.json",
        "result": "SCN1_c2_result.json",
        "expected_agents": 5,
        "expected_groups": 2,
    },
    {
        "scenario": "SCN2",
        "name": "Missed Therapy",
        "handoff": "c1_handoff_SCN2_backup.json",
        "result": "SCN2_c2_result.json",
        "expected_agents": 5,
        "expected_groups": 2,
    },
    {
        "scenario": "SCN3",
        "name": "Device Failure",
        "handoff": "c1_handoff_SCN3_backup.json",
        "result": "SCN3_c2_result.json",
        "expected_agents": 6,
        "expected_groups": 3,
    },
    {
        "scenario": "SCN4",
        "name": "Device Recall",
        "handoff": "c1_handoff_SCN4_backup.json",
        "result": "SCN4_c2_result.json",
        "expected_agents": 8,
        "expected_groups": 3,
    },
    {
        "scenario": "SCN5",
        "name": "Firmware Update Campaign",
        "handoff": "c1_handoff.json",
        "result": "SCN5_c2_result.json",
        "expected_agents": 8,
        "expected_groups": 3,
    },
]


# =====================================================
# JSON LOADER
# =====================================================

def load_json(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(
            f"Integration file not found: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            f"Expected a JSON object: {path}"
        )

    return data


# =====================================================
# TEST-ONLY QUERY CLASSIFIER
# =====================================================

class TestQueryClassifier:
    """
    Deterministic classifier for integration testing.

    The actual LangGraph node and routing are executed.
    Only the external Gemini classification call is replaced.
    """

    def classify(self, user_query: str):
        return SimpleNamespace(
            query_type=QueryType.OPERATIONAL_BRIEFING,
            query_intent="Prepare a scenario operational briefing.",
            query_entities={},
            confidence=1.0,
            clarification_required=False,
            clarification_message=None,
        )


# =====================================================
# TEST-ONLY RETRIEVAL SERVICE
# =====================================================

class TestRetrievalService:
    """
    Returns no operational database records.

    This verifies that S6 can continue using C2 context
    without treating mock agent outputs as database evidence.
    """

    def retrieve(
        self,
        query,
        query_entities,
        permitted_scope,
        authorization_decision,
    ):
        assert authorization_decision == "ALLOW"
        assert "operational_data" in permitted_scope

        return {
            "retrieved_records": [],
            "retrieval_sources": [],
            "status": "not_found",
            "error": None,
        }


# =====================================================
# TEST-ONLY SYNTHESIS SERVICE
# =====================================================

class TestSynthesisService:
    """
    Controlled synthesis response for graph integration tests.

    This replaces the external Gemini call, not the S6
    synthesis node or LangGraph workflow.
    """

    def synthesize(
        self,
        user_query,
        query_type,
        retrieved_records,
        evidence_sources,
        memory_context=None,
        agent_outputs=None,
    ):
        agent_outputs = agent_outputs or []

        assert len(agent_outputs) > 0

        assert retrieved_records == []

        assert evidence_sources == []

        assert all(
            item.get("status") == "SUCCESS"
            for item in agent_outputs
        )

        assert all(
            item.get("provenance", {}).get("mock_execution") is True
            for item in agent_outputs
        )

        return {
            "title": "Scenario Integration Test Briefing",
            "summary": (
                "S6 successfully processed the C2 specialist-agent "
                "outputs. The supplied agent outputs are simulated "
                "and do not establish real operational findings."
            ),
            "key_facts": [],
            "operational_status": "unknown",
            "identified_risks": [],
            "recommendations": [
                "Integrate the real specialist-agent outputs "
                "before using this briefing for operational decisions."
            ],
            "evidence_source_ids": [],
            "limitations": [
                "C2 specialist-agent outputs are mock execution results.",
                "No authorized operational database records were retrieved.",
                "No real operational findings have been verified.",
            ],
            "synthesis_status": "success",
        }


# =====================================================
# FIXTURES
# =====================================================

@pytest.fixture
def test_services(monkeypatch):

    # Explicit test-only C3 policy.
    # This does not modify the production/default policy.

    test_authorization_service = AuthorizationService(
        policy_rules={
            "operations_manager": {
                "allowed_actions": [
                    "read_operational_data"
                ],
                "allowed_scope": [
                    "operational_data"
                ],
                "protected_fields": [],
            }
        },
        policy_version="integration-test-policy-v1",
    )

    monkeypatch.setattr(
        "app.graph.nodes.QueryClassifier",
        TestQueryClassifier,
    )

    monkeypatch.setattr(
        "app.graph.nodes.get_authorization_service",
        lambda: test_authorization_service,
    )

    monkeypatch.setattr(
        "app.graph.nodes.get_retrieval_service",
        lambda: TestRetrievalService(),
    )

    monkeypatch.setattr(
        "app.graph.nodes.get_synthesis_service",
        lambda: TestSynthesisService(),
    )


# =====================================================
# FULL S6 LANGGRAPH SCENARIO EXECUTION
# =====================================================

@pytest.mark.parametrize(
    "scenario",
    SCENARIOS,
    ids=[item["scenario"] for item in SCENARIOS],
)
def test_full_s6_langgraph_scenario_execution(
    scenario,
    test_services,
):

    # -------------------------------------------------
    # 1. Load actual C1 handoff and C2 result
    # -------------------------------------------------

    c1_handoff = load_json(
        C2_INPUT_DIR / scenario["handoff"]
    )

    c2_result = load_json(
        C2_RESULT_DIR / scenario["result"]
    )

    # -------------------------------------------------
    # 2. Adapt C1/C2 data into an S6 request
    # -------------------------------------------------

    from app.integrations.c2_adapter import C2HandoffAdapter

    adapter = C2HandoffAdapter()

    s6_request = adapter.adapt(
        c1_handoff=c1_handoff,
        c2_result=c2_result,
        user_query=(
            f"Prepare an operational briefing for "
            f"{scenario['name']}."
        ),
        user_id="integration_test_operator",
        user_role="operations_manager",
        requested_scope=["operational_data"],
    )

    # -------------------------------------------------
    # 3. Verify adapter output before graph execution
    # -------------------------------------------------

    assert len(s6_request["agent_outputs"]) == (
        scenario["expected_agents"]
    )

    assert s6_request["integration_metadata"]["contains_mock_data"] is True

    assert s6_request["integration_metadata"]["production_data_verified"] is False

    # -------------------------------------------------
    # 4. Execute the actual S6 application and LangGraph
    # -------------------------------------------------

    application = S6Application()

    result = application.process_request(
        s6_request
    )

    # -------------------------------------------------
    # 5. Validate application execution
    # -------------------------------------------------

    assert result["status"] == "success", (
        f"S6 application failed for {scenario['scenario']}: "
        f"{result}"
    )

    response = result["s6_response"]

    assert response["request_id"] == s6_request["request_id"]

    assert response["response_status"] == "success"

    assert response["answer"]

    # -------------------------------------------------
    # 6. Validate mock-data disclosure
    # -------------------------------------------------

    limitations = response["limitations"]

    combined_limitations = " ".join(
        str(item) for item in limitations
    ).lower()

    assert "mock" in combined_limitations or (
        "simulated" in combined_limitations
    )

    assert "real operational findings" in (
        response["answer"].lower()
    )

    # -------------------------------------------------
    # 7. Validate evidence separation
    # -------------------------------------------------

    assert response["evidence_sources"] == []

    # -------------------------------------------------
    # 8. Scenario completion
    # -------------------------------------------------

    print(
        f"\n{scenario['scenario']} - {scenario['name']}: "
        f"S6 LangGraph execution successful "
        f"({scenario['expected_agents']} C2 agent outputs)"
    )


# =====================================================
# INPUT FILE AVAILABILITY
# =====================================================

def test_all_scenario_input_files_are_available():

    assert C2_INPUT_DIR.exists()

    assert C2_RESULT_DIR.exists()

    for scenario in SCENARIOS:
        assert (
            C2_INPUT_DIR / scenario["handoff"]
        ).exists()

        assert (
            C2_RESULT_DIR / scenario["result"]
        ).exists()
