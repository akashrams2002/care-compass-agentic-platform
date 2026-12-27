
from unittest.mock import Mock

import pytest

from app.c2.supervisor.execution_group_manager import (
    ExecutionGroupManager,
    ExecutionGroupManagerError,
)


def make_plan(modes):
    return {
        "request_id": "REQ001",
        "workflow_id": "WF001",
        "plan_status": "READY",
        "execution_groups": [
            {
                "group_number": index,
                "group_id": f"G{index}",
                "execution_mode": mode,
                "group_status": "PENDING",
                "agents": [
                    {
                        "agent_id": f"A{index}",
                        "demo": "DEVICE",
                        "execution_status": "PENDING",
                    }
                ],
            }
            for index, mode in enumerate(modes, start=1)
        ],
    }


def make_agent_result(
    status,
    retryable=False,
    agent_id="A1",
    demo="DEVICE",
    error=None,
):
    return {
        "demo": demo,
        "agent_id": agent_id,
        "agent_name": agent_id,
        "status": status,
        "retryable": retryable,
        "error": error,
        "output": {"message": status.lower()},
    }


def make_group_data(agent_results, status=None, stopped_at=None):
    successful = sum(
        item["status"] == "SUCCESS"
        for item in agent_results
    )
    failed = sum(
        item["status"] == "FAILED"
        for item in agent_results
    )

    return {
        "status": status or ("FAILED" if failed else "SUCCESS"),
        "total_agents": len(agent_results),
        "successful_agents": successful,
        "failed_agents": failed,
        "agent_results": agent_results,
        "execution_order": [
            f"{item['demo']}/{item['agent_id']}"
            for item in agent_results
        ],
        "stopped_at": stopped_at,
    }


def make_executor_object(data):
    result = Mock()
    result.to_dict.return_value = data
    return result


@pytest.fixture
def executors():
    return Mock(), Mock()


def test_sequential_group_is_executed(executors):
    parallel, sequential = executors
    sequential.execute.return_value = make_executor_object(
        make_group_data([make_agent_result("SUCCESS")])
    )

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(make_plan(["sequential"]))

    assert result.status == "SUCCESS"
    assert result.successful_groups == 1
    assert result.failed_groups == 0
    sequential.execute.assert_called_once()
    parallel.execute.assert_not_called()


def test_parallel_group_is_executed(executors):
    parallel, sequential = executors
    parallel.execute.return_value = make_executor_object(
        make_group_data([make_agent_result("SUCCESS")])
    )

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(make_plan(["parallel"]))

    assert result.status == "SUCCESS"
    assert result.successful_groups == 1
    parallel.execute.assert_called_once()
    sequential.execute.assert_not_called()


def test_mixed_groups_execute_in_order(executors):
    parallel, sequential = executors

    sequential.execute.return_value = make_executor_object(
        make_group_data([make_agent_result("SUCCESS")])
    )
    parallel.execute.return_value = make_executor_object(
        make_group_data(
            [make_agent_result("SUCCESS", agent_id="A2")],
        )
    )

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(
        make_plan(["sequential", "parallel"])
    )

    assert result.status == "SUCCESS"
    assert result.total_groups == 2
    assert result.successful_groups == 2
    assert sequential.execute.call_count == 1
    assert parallel.execute.call_count == 1


def test_failed_group_skips_remaining_groups(executors):
    parallel, sequential = executors

    sequential.execute.return_value = make_executor_object(
        make_group_data(
            [make_agent_result("FAILED", error="permanent")],
            stopped_at="DEVICE/A1",
        )
    )

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    plan = make_plan(["sequential", "parallel"])
    result = manager.execute(plan)

    assert result.status == "FAILED"
    assert result.failed_groups == 1
    assert result.skipped_groups == 1
    assert sequential.execute.call_count == 1
    parallel.execute.assert_not_called()


def test_invalid_plan_status_is_rejected(executors):
    parallel, sequential = executors
    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    plan = make_plan(["sequential"])
    plan["plan_status"] = "INVALID"

    with pytest.raises(ExecutionGroupManagerError):
        manager.execute(plan)

    parallel.execute.assert_not_called()
    sequential.execute.assert_not_called()


def test_empty_execution_groups_are_rejected(executors):
    parallel, sequential = executors
    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    with pytest.raises(ExecutionGroupManagerError):
        manager.execute(make_plan([]))

    parallel.execute.assert_not_called()
    sequential.execute.assert_not_called()


def test_execution_plan_status_is_updated(executors):
    parallel, sequential = executors

    sequential.execute.return_value = make_executor_object(
        make_group_data([make_agent_result("SUCCESS")])
    )

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    plan = make_plan(["sequential"])
    manager.execute(plan)

    assert plan["plan_status"] == "SUCCESS"
    assert plan["execution_groups"][0]["group_status"] == "SUCCESS"
    assert (
        plan["execution_groups"][0]["agents"][0]["execution_status"]
        == "SUCCESS"
    )


def test_all_groups_are_validated_before_execution(executors):
    parallel, sequential = executors

    plan = make_plan(["sequential", "parallel"])
    plan["execution_groups"][1] = "not-a-group-dictionary"

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    with pytest.raises(ExecutionGroupManagerError):
        manager.execute(plan)

    parallel.execute.assert_not_called()
    sequential.execute.assert_not_called()


def test_duplicate_group_ids_are_rejected_before_execution(executors):
    parallel, sequential = executors

    plan = make_plan(["sequential", "parallel"])
    plan["execution_groups"][1]["group_id"] = "G1"

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    with pytest.raises(ExecutionGroupManagerError, match="Duplicate"):
        manager.execute(plan)

    parallel.execute.assert_not_called()
    sequential.execute.assert_not_called()


def test_invalid_agent_configuration_is_rejected_before_execution(executors):
    parallel, sequential = executors

    plan = make_plan(["sequential", "parallel"])
    plan["execution_groups"][1]["agents"][0]["demo"] = ""

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    with pytest.raises(ExecutionGroupManagerError, match="demo"):
        manager.execute(plan)

    parallel.execute.assert_not_called()
    sequential.execute.assert_not_called()


def test_non_dictionary_group_is_rejected_before_execution(executors):
    parallel, sequential = executors

    plan = make_plan(["sequential", "parallel"])
    plan["execution_groups"][1] = None

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    with pytest.raises(ExecutionGroupManagerError):
        manager.execute(plan)

    parallel.execute.assert_not_called()
    sequential.execute.assert_not_called()


def test_non_dictionary_initial_input_is_rejected(executors):
    parallel, sequential = executors

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    with pytest.raises(ExecutionGroupManagerError, match="Initial input"):
        manager.execute(
            make_plan(["sequential"]),
            initial_input="invalid",
        )

    parallel.execute.assert_not_called()
    sequential.execute.assert_not_called()


def test_invalid_executor_result_is_converted_to_group_failure(executors):
    parallel, sequential = executors
    sequential.execute.return_value = object()

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(
        make_plan(["sequential", "parallel"])
    )

    assert result.status == "FAILED"
    assert result.failed_groups == 1
    assert result.skipped_groups == 1
    assert "invalid result" in result.group_results[0]["error"].lower()
    parallel.execute.assert_not_called()


def test_sequential_unexecuted_agents_are_marked_skipped(executors):
    parallel, sequential = executors

    plan = make_plan(["sequential"])
    plan["execution_groups"][0]["agents"] = [
        {"agent_id": "A1", "demo": "DEVICE"},
        {"agent_id": "A2", "demo": "DEVICE"},
    ]

    sequential.execute.return_value = make_executor_object(
        make_group_data(
            [
                make_agent_result("FAILED", error="permanent"),
            ],
            stopped_at="DEVICE/A1",
        )
    )

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(plan)

    statuses = [
        agent["execution_status"]
        for agent in plan["execution_groups"][0]["agents"]
    ]

    assert statuses == ["FAILED", "SKIPPED"]
    assert result.group_results[0]["stopped_at"] == "DEVICE/A1"


def test_retryable_agent_failure_is_retried_once_and_recovers(executors):
    parallel, sequential = executors

    sequential.execute.side_effect = [
        make_executor_object(
            make_group_data(
                [
                    make_agent_result(
                        "FAILED",
                        True,
                        error="temporary",
                    )
                ],
                stopped_at="DEVICE/A1",
            )
        ),
        make_executor_object(
            make_group_data([make_agent_result("SUCCESS")])
        ),
    ]

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(make_plan(["sequential"]))
    agent = result.group_results[0]["agent_results"][0]

    assert result.status == "SUCCESS"
    assert sequential.execute.call_count == 2
    assert agent["status"] == "SUCCESS"
    assert [
        item["status"] for item in agent["attempt_history"]
    ] == ["FAILED", "SUCCESS"]


def test_non_retryable_agent_failure_is_not_retried(executors):
    parallel, sequential = executors

    sequential.execute.return_value = make_executor_object(
        make_group_data(
            [
                make_agent_result(
                    "FAILED",
                    False,
                    error="permanent",
                )
            ],
            stopped_at="DEVICE/A1",
        )
    )

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(make_plan(["sequential"]))

    assert result.status == "FAILED"
    sequential.execute.assert_called_once()


def test_retryable_failure_that_fails_again_exhausts_retry_limit(executors):
    parallel, sequential = executors

    sequential.execute.side_effect = [
        make_executor_object(
            make_group_data(
                [
                    make_agent_result(
                        "FAILED",
                        True,
                        error="temporary-1",
                    )
                ],
                stopped_at="DEVICE/A1",
            )
        ),
        make_executor_object(
            make_group_data(
                [
                    make_agent_result(
                        "FAILED",
                        True,
                        error="temporary-2",
                    )
                ],
                stopped_at="DEVICE/A1",
            )
        ),
    ]

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
        max_retries=1,
    )

    result = manager.execute(make_plan(["sequential"]))
    agent = result.group_results[0]["agent_results"][0]

    assert result.status == "FAILED"
    assert sequential.execute.call_count == 2
    assert len(agent["attempt_history"]) == 2
    assert agent["status"] == "FAILED"


def test_parallel_retry_only_reexecutes_failed_agent(executors):
    parallel, sequential = executors

    plan = make_plan(["parallel"])
    plan["execution_groups"][0]["agents"] = [
        {"agent_id": "A1", "demo": "DEVICE"},
        {"agent_id": "A2", "demo": "DEVICE"},
    ]

    parallel.execute.side_effect = [
        make_executor_object(
            make_group_data(
                [
                    make_agent_result("SUCCESS", agent_id="A1"),
                    make_agent_result(
                        "FAILED",
                        True,
                        agent_id="A2",
                        error="temporary",
                    ),
                ]
            )
        ),
        make_executor_object(
            make_group_data(
                [make_agent_result("SUCCESS", agent_id="A2")]
            )
        ),
    ]

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(plan)

    assert result.status == "SUCCESS"
    assert parallel.execute.call_count == 2

    retry_call_group = parallel.execute.call_args_list[1].kwargs["group"]

    assert [
        agent["agent_id"] for agent in retry_call_group["agents"]
    ] == ["A2"]

    assert [
        item["agent_id"]
        for item in result.group_results[0]["agent_results"]
    ] == ["A1", "A2"]


def test_sequential_retry_recovery_continues_only_unexecuted_tail(executors):
    parallel, sequential = executors

    plan = make_plan(["sequential"])
    plan["execution_groups"][0]["agents"] = [
        {"agent_id": "A1", "demo": "DEVICE"},
        {"agent_id": "A2", "demo": "DEVICE"},
        {"agent_id": "A3", "demo": "DEVICE"},
    ]

    sequential.execute.side_effect = [
        make_executor_object(
            make_group_data(
                [
                    make_agent_result("SUCCESS", agent_id="A1"),
                    make_agent_result(
                        "FAILED",
                        True,
                        agent_id="A2",
                        error="temporary",
                    ),
                ],
                stopped_at="DEVICE/A2",
            )
        ),
        make_executor_object(
            make_group_data(
                [make_agent_result("SUCCESS", agent_id="A2")]
            )
        ),
        make_executor_object(
            make_group_data(
                [make_agent_result("SUCCESS", agent_id="A3")]
            )
        ),
    ]

    manager = ExecutionGroupManager(
        parallel_executor=parallel,
        sequential_executor=sequential,
    )

    result = manager.execute(plan)

    assert result.status == "SUCCESS"
    assert sequential.execute.call_count == 3

    assert [
        item["agent_id"]
        for item in result.group_results[0]["agent_results"]
    ] == ["A1", "A2", "A3"]

    assert [
        item["status"]
        for item in result.group_results[0]["agent_results"]
    ] == ["SUCCESS", "SUCCESS", "SUCCESS"]

    tail_input = sequential.execute.call_args_list[2].kwargs["initial_input"]

    assert [
        item["agent_id"]
        for item in tail_input["previous_agent_results"]
    ] == ["A1", "A2"]

