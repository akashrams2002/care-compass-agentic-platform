
from dataclasses import dataclass
from typing import Any

from app.c2.supervisor.parallel_executor import ParallelExecutor
from app.c2.supervisor.sequential_executor import SequentialExecutor


class ExecutionGroupManagerError(Exception):
    """Raised when execution group management fails."""


@dataclass
class ExecutionGroupManagerResult:
    request_id: str | None
    workflow_id: str | None
    status: str
    total_groups: int
    successful_groups: int
    failed_groups: int
    skipped_groups: int
    group_results: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "workflow_id": self.workflow_id,
            "status": self.status,
            "total_groups": self.total_groups,
            "successful_groups": self.successful_groups,
            "failed_groups": self.failed_groups,
            "skipped_groups": self.skipped_groups,
            "group_results": self.group_results,
        }


class ExecutionGroupManager:
    """Execute ordered groups with controlled retry and recovery."""

    def __init__(
        self,
        parallel_executor=None,
        sequential_executor=None,
        max_retries: int = 1,
    ):
        if not isinstance(max_retries, int) or max_retries < 0:
            raise ValueError(
                "max_retries must be a non-negative integer."
            )

        self.parallel_executor = (
            parallel_executor
            if parallel_executor is not None
            else ParallelExecutor()
        )

        self.sequential_executor = (
            sequential_executor
            if sequential_executor is not None
            else SequentialExecutor()
        )

        self.max_retries = max_retries

    @staticmethod
    def _get_mode(group: dict[str, Any]) -> str:
        mode = group.get("mode", group.get("execution_mode"))

        if not isinstance(mode, str):
            return ""

        return mode.strip().lower()

    @classmethod
    def _validate_execution_plan(
        cls,
        execution_plan: dict[str, Any],
    ) -> list[dict[str, Any]]:

        if not isinstance(execution_plan, dict):
            raise ExecutionGroupManagerError(
                "Execution plan must be a dictionary."
            )

        if execution_plan.get("plan_status") != "READY":
            raise ExecutionGroupManagerError(
                "Execution plan is not READY."
            )

        groups = execution_plan.get("execution_groups")

        if not isinstance(groups, list) or not groups:
            raise ExecutionGroupManagerError(
                "Execution plan contains no execution groups."
            )

        seen_group_ids = set()

        for group_index, group in enumerate(groups, start=1):

            if not isinstance(group, dict):
                raise ExecutionGroupManagerError(
                    f"Execution group {group_index} must be a dictionary."
                )

            group_id = group.get("group_id")

            if not isinstance(group_id, str) or not group_id.strip():
                raise ExecutionGroupManagerError(
                    f"Execution group {group_index} has an invalid group ID."
                )

            if group_id in seen_group_ids:
                raise ExecutionGroupManagerError(
                    f"Duplicate execution group ID: {group_id}."
                )

            seen_group_ids.add(group_id)

            mode = cls._get_mode(group)

            if mode not in ("parallel", "sequential"):
                raise ExecutionGroupManagerError(
                    f"Group {group_id} has an unsupported execution mode."
                )

            agents = group.get("agents")

            if not isinstance(agents, list) or not agents:
                raise ExecutionGroupManagerError(
                    f"Group {group_id} has no valid agents."
                )

            seen_agents = set()

            for agent_index, agent in enumerate(agents, start=1):

                if not isinstance(agent, dict):
                    raise ExecutionGroupManagerError(
                        f"Agent {agent_index} in group {group_id} "
                        "must be a dictionary."
                    )

                agent_id = agent.get("agent_id")
                demo = agent.get("demo")

                if not isinstance(agent_id, str) or not agent_id.strip():
                    raise ExecutionGroupManagerError(
                        f"Agent {agent_index} in group {group_id} "
                        "has an invalid agent ID."
                    )

                if not isinstance(demo, str) or not demo.strip():
                    raise ExecutionGroupManagerError(
                        f"Agent {agent_id} in group {group_id} "
                        "has an invalid demo."
                    )

                agent_key = (demo.strip().upper(), agent_id.strip())

                if agent_key in seen_agents:
                    raise ExecutionGroupManagerError(
                        f"Duplicate agent {demo}/{agent_id} "
                        f"in group {group_id}."
                    )

                seen_agents.add(agent_key)

        return groups

    @staticmethod
    def _normalize_executor_result(
        result: Any,
        group_id: str,
        mode: str,
        agent_count: int,
    ) -> dict[str, Any]:

        if not hasattr(result, "to_dict"):
            raise ExecutionGroupManagerError(
                f"Executor returned an invalid result for group {group_id}."
            )

        data = result.to_dict()

        if not isinstance(data, dict):
            raise ExecutionGroupManagerError(
                f"Executor returned a non-dictionary result for group {group_id}."
            )

        agent_results = data.get("agent_results", [])
        execution_order = data.get("execution_order", [])

        if (
            not isinstance(agent_results, list)
            or any(not isinstance(item, dict) for item in agent_results)
        ):
            raise ExecutionGroupManagerError(
                f"Executor returned invalid agent results for group {group_id}."
            )

        if not isinstance(execution_order, list):
            raise ExecutionGroupManagerError(
                f"Invalid execution order for group {group_id}."
            )

        status = data.get("status")

        if status not in ("SUCCESS", "FAILED", "INCOMPLETE"):
            status = "FAILED"

        return {
            "group_id": group_id,
            "mode": mode,
            "status": status,
            "total_agents": data.get("total_agents", agent_count),
            "successful_agents": data.get("successful_agents", 0),
            "failed_agents": data.get("failed_agents", 0),
            "agent_results": agent_results,
            "execution_order": execution_order,
            "stopped_at": data.get("stopped_at"),
            "error": data.get("error"),
        }

    def _run(
        self,
        mode,
        group_id,
        agents,
        request_id,
        decision_id,
        workflow_id,
        group_input,
    ):

        executor_group = {
            "group_id": group_id,
            "mode": mode,
            "agents": agents,
        }

        executor = (
            self.parallel_executor
            if mode == "parallel"
            else self.sequential_executor
        )

        result = executor.execute(
            group=executor_group,
            request_id=request_id,
            decision_id=decision_id,
            workflow_id=workflow_id,
            initial_input=group_input,
        )

        return self._normalize_executor_result(
            result,
            group_id,
            mode,
            len(agents),
        )

    @staticmethod
    def _agent_key(agent: dict[str, Any]):
        return (
            str(agent.get("demo", "")).upper(),
            agent.get("agent_id"),
        )

    def _retry_group(
        self,
        result_data,
        agents,
        mode,
        group_id,
        request_id,
        decision_id,
        workflow_id,
        group_input,
    ):
        results = list(result_data["agent_results"])

        attempts = {}

        for item in results:
            attempts[self._agent_key(item)] = [
                {
                    "attempt": 1,
                    "status": item.get("status"),
                    "error": item.get("error"),
                }
            ]

        failed_retryable = [
            item for item in results
            if (
                item.get("status") == "FAILED"
                and item.get("retryable") is True
            )
        ]

        for failed in failed_retryable:

            key = self._agent_key(failed)

            agent_config = next(
                (
                    agent for agent in agents
                    if self._agent_key(agent) == key
                ),
                None,
            )

            if agent_config is None:
                continue

            history = attempts[key]
            retry_data = None

            retry_input = dict(group_input)

            if mode == "sequential":
                stopped_agent_id = failed.get("agent_id")

                prior_results = []

                for item in results:
                    if item.get("agent_id") == stopped_agent_id:
                        break

                    if item.get("status") == "SUCCESS":
                        prior_results.append({
                            "demo": item.get("demo"),
                            "agent_id": item.get("agent_id"),
                            "agent_name": item.get("agent_name"),
                            "status": item.get("status"),
                            "output": item.get("output", {}),
                        })

                retry_input["previous_agent_results"] = prior_results

            for retry_number in range(1, self.max_retries + 1):

                try:
                    one_result = self._run(
                        mode,
                        group_id,
                        [agent_config],
                        request_id,
                        decision_id,
                        workflow_id,
                        retry_input,
                    )

                    retry_data = (
                        one_result["agent_results"][0]
                        if one_result["agent_results"]
                        else None
                    )

                except Exception as exc:
                    retry_data = {
                        "demo": agent_config["demo"],
                        "agent_id": agent_config["agent_id"],
                        "status": "FAILED",
                        "retryable": False,
                        "error": str(exc),
                    }

                history.append({
                    "attempt": retry_number + 1,
                    "status": (
                        retry_data or {}
                    ).get("status", "FAILED"),
                    "error": (
                        retry_data or {}
                    ).get("error"),
                })

                if retry_data and retry_data.get("status") == "SUCCESS":
                    retry_data["retryable"] = False
                    break

                if (
                    not retry_data
                    or retry_data.get("retryable") is not True
                ):
                    break

            if retry_data is not None:
                retry_data["attempt_history"] = history

                for index, old in enumerate(results):
                    if self._agent_key(old) == key:
                        results[index] = retry_data
                        break

        # Continue the sequential group only if its stopped agent recovered.
        if mode == "sequential" and result_data.get("stopped_at"):

            stopped_at = result_data["stopped_at"]

            if "/" in stopped_at:
                stopped_demo, stopped_agent = stopped_at.split("/", 1)
            else:
                stopped_demo, stopped_agent = "", stopped_at

            stopped_result = next(
                (
                    item for item in results
                    if (
                        item.get("agent_id") == stopped_agent
                        and (
                            not stopped_demo
                            or str(item.get("demo", "")).upper()
                            == stopped_demo.upper()
                        )
                    )
                ),
                None,
            )

            if stopped_result and stopped_result.get("status") == "SUCCESS":

                stopped_index = next(
                    (
                        index for index, agent in enumerate(agents)
                        if (
                            agent.get("agent_id") == stopped_agent
                            and (
                                not stopped_demo
                                or str(agent.get("demo", "")).upper()
                                == stopped_demo.upper()
                            )
                        )
                    ),
                    -1,
                )

                tail = agents[stopped_index + 1:]

                if tail:
                    recovered_history = [
                        {
                            "demo": item.get("demo"),
                            "agent_id": item.get("agent_id"),
                            "agent_name": item.get("agent_name"),
                            "status": item.get("status"),
                            "output": item.get("output", {}),
                        }
                        for item in results
                        if item.get("status") == "SUCCESS"
                    ]

                    tail_input = dict(group_input)
                    tail_input["previous_agent_results"] = recovered_history

                    tail_data = self._run(
                        mode,
                        group_id,
                        tail,
                        request_id,
                        decision_id,
                        workflow_id,
                        tail_input,
                    )

                    results.extend(tail_data["agent_results"])

                    result_data["execution_order"] = (
                        list(result_data["execution_order"])
                        + tail_data["execution_order"]
                    )

                    result_data["stopped_at"] = tail_data.get("stopped_at")

        result_data["agent_results"] = results

        result_data["successful_agents"] = sum(
            item.get("status") == "SUCCESS"
            for item in results
        )

        result_data["failed_agents"] = sum(
            item.get("status") == "FAILED"
            for item in results
        )

        result_data["total_agents"] = len(agents)

        result_data["status"] = (
            "SUCCESS"
            if result_data["successful_agents"] == len(agents)
            else "FAILED"
        )

        return result_data

    def execute(
        self,
        execution_plan: dict[str, Any],
        decision_id: str | None = None,
        initial_input: dict[str, Any] | None = None,
    ) -> ExecutionGroupManagerResult:

        groups = self._validate_execution_plan(execution_plan)

        if initial_input is not None and not isinstance(initial_input, dict):
            raise ExecutionGroupManagerError(
                "Initial input must be a dictionary when provided."
            )

        request_id = execution_plan.get("request_id")
        workflow_id = execution_plan.get("workflow_id")

        base_input = dict(initial_input or {})

        group_results = []

        successful_groups = 0
        failed_groups = 0
        skipped_groups = 0

        execution_failed = False

        for group in groups:

            group_id = group["group_id"]
            mode = self._get_mode(group)
            agents = group["agents"]

            if execution_failed:

                group["group_status"] = "SKIPPED"

                for agent in agents:
                    agent["execution_status"] = "SKIPPED"

                group_results.append({
                    "group_id": group_id,
                    "group_number": group.get("group_number"),
                    "execution_mode": mode,
                    "status": "SKIPPED",
                    "total_agents": len(agents),
                    "successful_agents": 0,
                    "failed_agents": 0,
                    "skipped_agents": len(agents),
                    "reason": "Previous execution group failed.",
                    "agent_results": [],
                    "execution_order": [],
                })

                skipped_groups += 1
                continue

            group_input = {
                **base_input,
                "previous_group_results": list(group_results),
            }

            try:
                result_data = self._run(
                    mode,
                    group_id,
                    agents,
                    request_id,
                    decision_id,
                    workflow_id,
                    group_input,
                )

                result_data = self._retry_group(
                    result_data,
                    agents,
                    mode,
                    group_id,
                    request_id,
                    decision_id,
                    workflow_id,
                    group_input,
                )

            except Exception as exc:
                result_data = {
                    "group_id": group_id,
                    "mode": mode,
                    "status": "FAILED",
                    "total_agents": len(agents),
                    "successful_agents": 0,
                    "failed_agents": len(agents),
                    "agent_results": [],
                    "execution_order": [],
                    "stopped_at": None,
                    "error": str(exc),
                }

            group_status = result_data["status"]
            group["group_status"] = group_status

            agent_results = result_data["agent_results"]

            results_by_key = {
                self._agent_key(item): item
                for item in agent_results
            }

            for agent in agents:
                agent_result = results_by_key.get(
                    self._agent_key(agent)
                )

                if agent_result is not None:
                    agent["execution_status"] = agent_result.get(
                        "status", "UNKNOWN"
                    )
                elif mode == "sequential" and result_data.get("stopped_at"):
                    agent["execution_status"] = "SKIPPED"
                else:
                    agent["execution_status"] = "UNKNOWN"

            group_result = {
                "group_id": group_id,
                "group_number": group.get("group_number"),
                "execution_mode": mode,
                "status": group_status,
                "total_agents": result_data["total_agents"],
                "successful_agents": result_data["successful_agents"],
                "failed_agents": result_data["failed_agents"],
                "agent_results": agent_results,
                "execution_order": result_data["execution_order"],
            }

            if result_data.get("stopped_at") is not None:
                group_result["stopped_at"] = result_data["stopped_at"]

            if result_data.get("error"):
                group_result["error"] = result_data["error"]

            group_results.append(group_result)

            if group_status == "SUCCESS":
                successful_groups += 1
            else:
                failed_groups += 1
                execution_failed = True

        execution_plan["plan_status"] = (
            "FAILED" if failed_groups else "SUCCESS"
        )

        return ExecutionGroupManagerResult(
            request_id=request_id,
            workflow_id=workflow_id,
            status="FAILED" if failed_groups else "SUCCESS",
            total_groups=len(groups),
            successful_groups=successful_groups,
            failed_groups=failed_groups,
            skipped_groups=skipped_groups,
            group_results=group_results,
        )


execution_group_manager = ExecutionGroupManager()
