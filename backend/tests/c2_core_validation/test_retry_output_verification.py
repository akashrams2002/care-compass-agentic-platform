
import json

from app.c2.supervisor.execution_group_manager import ExecutionGroupManager


class FakeExecutionResult:
    """Provides the same to_dict interface as executor results."""

    def __init__(self, data):
        self.data = data

    def to_dict(self):
        return self.data


class ScriptedExecutor:
    """Returns predefined results to simulate controlled failures."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def execute(self, group, **kwargs):
        self.calls.append({
            "group_id": group["group_id"],
            "agents": list(group["agents"]),
            "initial_input": kwargs.get("initial_input", {}),
        })

        if not self.responses:
            raise AssertionError("Unexpected executor invocation.")

        return FakeExecutionResult(self.responses.pop(0))


def agent(agent_id):
    return {
        "demo": "DEVICE",
        "agent_id": agent_id,
    }


def success(agent_id):
    return {
        "demo": "DEVICE",
        "agent_id": agent_id,
        "agent_name": f"Agent {agent_id}",
        "status": "SUCCESS",
        "retryable": False,
        "output": {"result": f"{agent_id} completed"},
    }


def retryable_failure(agent_id):
    return {
        "demo": "DEVICE",
        "agent_id": agent_id,
        "agent_name": f"Agent {agent_id}",
        "status": "FAILED",
        "retryable": True,
        "error": "Simulated temporary failure",
        "output": {},
    }


def permanent_failure(agent_id):
    return {
        "demo": "DEVICE",
        "agent_id": agent_id,
        "agent_name": f"Agent {agent_id}",
        "status": "FAILED",
        "retryable": False,
        "error": "Simulated permanent failure",
        "output": {},
    }


def executor_result(
    agents,
    status,
    successful,
    failed,
    stopped_at=None,
):
    return {
        "status": status,
        "total_agents": len(agents),
        "successful_agents": successful,
        "failed_agents": failed,
        "agent_results": agents,
        "execution_order": [
            f"{item['demo']}/{item['agent_id']}"
            for item in agents
        ],
        "stopped_at": stopped_at,
    }


def make_plan(groups):
    return {
        "request_id": "RETRY-TEST-001",
        "workflow_id": "RETRY-TEST",
        "plan_status": "READY",
        "execution_groups": groups,
    }


def test_parallel_retry_history_survives_json_serialization():

    first_attempt = executor_result(
        [
            success("A"),
            retryable_failure("B"),
        ],
        "FAILED",
        successful=1,
        failed=1,
    )

    retry_attempt = executor_result(
        [success("B")],
        "SUCCESS",
        successful=1,
        failed=0,
    )

    parallel = ScriptedExecutor([
        first_attempt,
        retry_attempt,
    ])

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        max_retries=1,
    )

    plan = make_plan([
        {
            "group_id": "G1",
            "execution_mode": "parallel",
            "agents": [agent("A"), agent("B")],
        }
    ])

    result = manager.execute(plan).to_dict()

    # Verify the successful agent was not executed again.
    assert len(parallel.calls) == 2
    assert [
        item["agent_id"]
        for item in parallel.calls[0]["agents"]
    ] == ["A", "B"]

    assert [
        item["agent_id"]
        for item in parallel.calls[1]["agents"]
    ] == ["B"]

    group = result["group_results"][0]

    assert group["status"] == "SUCCESS"
    assert group["successful_agents"] == 2
    assert group["failed_agents"] == 0

    retried_agent = next(
        item
        for item in group["agent_results"]
        if item["agent_id"] == "B"
    )

    assert retried_agent["status"] == "SUCCESS"
    assert retried_agent["attempt_history"] == [
        {
            "attempt": 1,
            "status": "FAILED",
            "error": "Simulated temporary failure",
        },
        {
            "attempt": 2,
            "status": "SUCCESS",
            "error": None,
        },
    ]

    # Verify attempt history survives JSON serialization.
    serialized = json.dumps(result)
    restored = json.loads(serialized)

    restored_agent = next(
        item
        for item in restored["group_results"][0]["agent_results"]
        if item["agent_id"] == "B"
    )

    assert restored_agent["attempt_history"] == (
        retried_agent["attempt_history"]
    )


def test_sequential_retry_recovery_executes_only_remaining_tail():

    first_attempt = executor_result(
        [
            success("A"),
            retryable_failure("B"),
        ],
        "FAILED",
        successful=1,
        failed=1,
        stopped_at="DEVICE/B",
    )

    retry_attempt = executor_result(
        [success("B")],
        "SUCCESS",
        successful=1,
        failed=0,
    )

    tail_attempt = executor_result(
        [success("C")],
        "SUCCESS",
        successful=1,
        failed=0,
    )

    sequential = ScriptedExecutor([
        first_attempt,
        retry_attempt,
        tail_attempt,
    ])

    manager = ExecutionGroupManager(
        sequential_executor=sequential,
        max_retries=1,
    )

    plan = make_plan([
        {
            "group_id": "G1",
            "execution_mode": "sequential",
            "agents": [
                agent("A"),
                agent("B"),
                agent("C"),
            ],
        }
    ])

    result = manager.execute(plan).to_dict()

    assert len(sequential.calls) == 3

    # First run: A, B.
    assert [
        item["agent_id"]
        for item in sequential.calls[0]["agents"]
    ] == ["A", "B", "C"]

    # Retry: B only.
    assert [
        item["agent_id"]
        for item in sequential.calls[1]["agents"]
    ] == ["B"]

    # Recovery: C only.
    assert [
        item["agent_id"]
        for item in sequential.calls[2]["agents"]
    ] == ["C"]

    group = result["group_results"][0]

    assert group["status"] == "SUCCESS"
    assert group["successful_agents"] == 3
    assert group["failed_agents"] == 0

    retried_agent = next(
        item
        for item in group["agent_results"]
        if item["agent_id"] == "B"
    )

    assert retried_agent["attempt_history"][0]["status"] == "FAILED"
    assert retried_agent["attempt_history"][1]["status"] == "SUCCESS"

    assert [
        item["agent_id"]
        for item in group["agent_results"]
    ] == ["A", "B", "C"]


def test_unrecovered_failure_skips_downstream_groups():

    failed_group = executor_result(
        [permanent_failure("A")],
        "FAILED",
        successful=0,
        failed=1,
    )

    parallel = ScriptedExecutor([
        failed_group,
    ])

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        max_retries=1,
    )

    plan = make_plan([
        {
            "group_id": "G1",
            "execution_mode": "parallel",
            "agents": [agent("A")],
        },
        {
            "group_id": "G2",
            "execution_mode": "parallel",
            "agents": [agent("B")],
        },
    ])

    result = manager.execute(plan).to_dict()

    assert len(parallel.calls) == 1

    assert result["status"] == "FAILED"
    assert result["failed_groups"] == 1
    assert result["skipped_groups"] == 1

    assert result["group_results"][0]["status"] == "FAILED"
    assert result["group_results"][1]["status"] == "SKIPPED"

