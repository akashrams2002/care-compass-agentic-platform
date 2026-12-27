
import json
from pathlib import Path

import pytest

from app.integrations.c2_adapter import C2HandoffAdapter


# =====================================================
# PROJECT PATHS
# =====================================================

S6_PROJECT_DIR = Path(__file__).resolve().parents[1]

DESKTOP_DIR = S6_PROJECT_DIR.parent

C2_PROJECT_DIR = DESKTOP_DIR / "care_compass_c2"

C2_INPUT_DIR = C2_PROJECT_DIR / "input"

C2_RESULT_DIR = (
    C2_PROJECT_DIR / "output" / "s6_integration"
)


# =====================================================
# SCENARIO CONFIGURATION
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
            f"Required integration file not found: {path}\n"
            "Check that the C2 project is beside the S6 project "
            "and that s6_integration.zip was extracted into "
            "care_compass_c2/output/."
        )

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError(
            f"Expected a JSON object in {path}"
        )

    return data


# =====================================================
# FIXTURE
# =====================================================

@pytest.fixture
def adapter():
    return C2HandoffAdapter()


# =====================================================
# FIVE-SCENARIO INTEGRATION TEST
# =====================================================

@pytest.mark.parametrize(
    "scenario",
    SCENARIOS,
    ids=[item["scenario"] for item in SCENARIOS],
)
def test_c1_c2_adapter_integration(adapter, scenario):

    # -------------------------------------------------
    # 1. Load actual C1 handoff and C2 execution result
    # -------------------------------------------------

    c1_handoff = load_json(
        C2_INPUT_DIR / scenario["handoff"]
    )

    c2_result = load_json(
        C2_RESULT_DIR / scenario["result"]
    )

    # -------------------------------------------------
    # 2. Validate C2 execution result
    # -------------------------------------------------

    assert c2_result["c2_status"] == "EXECUTION_COMPLETED"

    assert c2_result["execution_authorized"] is True

    assert c2_result["execution_status"] == "SUCCESS"

    aggregated = c2_result["aggregated_result"]

    assert aggregated["status"] == "SUCCESS"

    assert aggregated["total_agents"] == scenario["expected_agents"]

    assert aggregated["total_groups"] == scenario["expected_groups"]

    assert len(aggregated["agent_results"]) == (
        scenario["expected_agents"]
    )

    # -------------------------------------------------
    # 3. Validate individual agent results
    # -------------------------------------------------

    for agent in aggregated["agent_results"]:
        assert agent["status"] == "SUCCESS"

        assert agent["agent_id"]

        assert agent["execution_id"]

        assert agent["mock_execution"] is True

    # -------------------------------------------------
    # 4. Adapt actual C1/C2 data for S6
    # -------------------------------------------------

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
    # 5. Validate S6 request
    # -------------------------------------------------

    assert s6_request["request_id"] == c1_handoff["request_id"]

    assert s6_request["request_id"] == c2_result["request_id"]

    assert s6_request["workflow_id"] == scenario["scenario"]

    assert len(s6_request["agent_outputs"]) == (
        scenario["expected_agents"]
    )

    assert s6_request["integration_metadata"]["source"] == (
        "C1_TO_C2_TO_S6"
    )

    assert s6_request["integration_metadata"]["contains_mock_data"] is True

    assert s6_request["integration_metadata"]["mock_agent_outputs"] == (
        scenario["expected_agents"]
    )

    assert s6_request["integration_metadata"]["real_agent_outputs"] == 0

    assert (
        s6_request["integration_metadata"]["production_data_verified"]
        is False
    )

    # -------------------------------------------------
    # 6. Validate scenario context
    # -------------------------------------------------

    scenario_context = s6_request[
        "request_context"
    ]["scenario_context"]

    assert scenario_context["workflow_id"] == scenario["scenario"]

    assert scenario_context["workflow_name"] == scenario["name"]

    # -------------------------------------------------
    # 7. Validate adapted agent outputs
    # -------------------------------------------------

    for agent_output in s6_request["agent_outputs"]:

        assert agent_output["status"] == "SUCCESS"

        assert agent_output["agent_id"]

        assert agent_output["provenance"]["source_component"] == "C2"

        assert agent_output["provenance"]["mock_execution"] is True

    print(
        f"\n{scenario['scenario']} - {scenario['name']}: "
        f"Adapter integration successful "
        f"({scenario['expected_agents']} agents)"
    )


# =====================================================
# PROJECT PATH VALIDATION
# =====================================================

def test_integration_files_are_available():

    assert C2_INPUT_DIR.exists(), (
        f"C2 input directory not found: {C2_INPUT_DIR}"
    )

    assert C2_RESULT_DIR.exists(), (
        f"C2 integration result directory not found: "
        f"{C2_RESULT_DIR}"
    )
