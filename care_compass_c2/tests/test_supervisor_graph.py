
import json
from pathlib import Path
from dataclasses import replace

from app.graph import nodes
from app.models.schemas import C1HandoffSchema
from app.graph.workflow import supervisor_graph


PROJECT_ROOT = Path(__file__).resolve().parents[1]
INPUT_FILE = PROJECT_ROOT / "input" / "c1_handoff.json"


def load_handoff():
    with INPUT_FILE.open("r", encoding="utf-8") as file:
        payload = json.load(file)
    return C1HandoffSchema.model_validate(payload)


def invoke_graph():
    handoff = load_handoff()
    return supervisor_graph.invoke({
        "handoff": handoff.model_dump(mode="json")
    })


def test_supervisor_graph_completes_full_execution():
    result = invoke_graph()

    assert result["final_status"] == "EXECUTION_COMPLETED"
    assert result["authorization_checked"] is True
    assert result["execution_authorized"] is True
    assert result["execution_status"] == "SUCCESS"
    assert result["supervisor_status"] == "COMPLETED"


def test_execution_plan_contains_all_agents_and_groups():
    handoff = load_handoff()
    result = invoke_graph()
    plan = result["execution_plan"]

    assert plan["total_agents"] == handoff.agent_chain.total_agents
    assert plan["total_groups"] == len(handoff.agent_chain.execution_groups)


def test_execution_group_order_is_preserved():
    handoff = load_handoff()
    result = invoke_graph()
    planned_groups = result["execution_plan"]["execution_groups"]

    for original, planned in zip(
        handoff.agent_chain.execution_groups,
        planned_groups,
    ):
        assert planned["group_id"] == original.group_id
        assert planned["execution_mode"] == original.mode


def test_all_mock_agents_execute_successfully():
    result = invoke_graph()
    group_results = result["execution_result"]["group_results"]
    agent_results = [
        agent_result
        for group in group_results
        for agent_result in group.get("agent_results", [])
    ]

    assert len(agent_results) == result["total_agents"]
    assert all(item["status"] == "SUCCESS" for item in agent_results)
    assert all(item["mock_execution"] is True for item in agent_results)


def test_parallel_and_sequential_groups_use_correct_executors():
    result = invoke_graph()
    group_results = result["execution_result"]["group_results"]

    assert [group["execution_mode"] for group in group_results] == [
        "parallel",
        "parallel",
        "sequential",
    ]
    assert all(group["status"] == "SUCCESS" for group in group_results)


def test_result_aggregation_contains_all_agent_results():
    result = invoke_graph()
    aggregated = result["aggregated_result"]

    assert aggregated["status"] == "SUCCESS"
    assert aggregated["total_agents"] == result["total_agents"]
    assert aggregated["successful_agents"] == result["total_agents"]
    assert aggregated["failed_agents"] == 0
    assert aggregated["skipped_agents"] == 0
    assert len(aggregated["agent_results"]) == result["total_agents"]


def test_execution_plan_and_agent_statuses_are_updated():
    result = invoke_graph()
    plan = result["execution_plan"]

    assert plan["plan_status"] == "SUCCESS"
    assert all(
        group["group_status"] == "SUCCESS"
        for group in plan["execution_groups"]
    )
    assert all(
        agent["execution_status"] == "SUCCESS"
        for group in plan["execution_groups"]
        for agent in group["agents"]
    )


def test_authorization_blocked_prevents_execution(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "settings",
        replace(nodes.settings, enable_mock_agents=False),
    )

    result = invoke_graph()

    assert result["final_status"] == "AUTHORIZATION_BLOCKED"
    assert result["execution_authorized"] is False
    assert result["execution_status"] == "NOT_STARTED"
    assert "execution_result" not in result or result["execution_result"] == {}
