
import copy
import json
from pathlib import Path

import pytest

from app.supervisor.handoff_validator import (
    validate_c1_handoff,
    HandoffValidationError,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

INPUT_FILE = PROJECT_ROOT / "input" / "c1_handoff.json"


@pytest.fixture
def valid_handoff():
    with INPUT_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def test_valid_handoff_is_accepted(valid_handoff):
    result = validate_c1_handoff(valid_handoff)

    assert result.router == "C1"
    assert result.handoff.target == "C2"
    assert result.workflow.workflow_id == "SCN3"


def test_wrong_router_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    payload["router"] = "C2"

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_wrong_target_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    payload["handoff"]["target"] = "C3"

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_routing_not_ready_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    payload["routing_ready"] = False

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_wrong_status_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    payload["status"] = "PENDING"

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_execution_already_started_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    payload["execution_started"] = True

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_c1_execution_permission_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    payload["handoff"]["execution_permission"] = True

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_agent_count_mismatch_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    payload["agent_chain"]["total_agents"] += 1

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_missing_workflow_is_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)
    del payload["workflow"]

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)


def test_duplicate_group_ids_are_rejected(valid_handoff):
    payload = copy.deepcopy(valid_handoff)

    groups = payload["agent_chain"]["execution_groups"]

    if len(groups) < 2:
        pytest.skip("At least two groups required.")

    groups[1]["group_id"] = groups[0]["group_id"]

    with pytest.raises(HandoffValidationError):
        validate_c1_handoff(payload)
