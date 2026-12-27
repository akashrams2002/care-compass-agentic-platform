
from concurrent.futures import ThreadPoolExecutor, Future
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.c2.agents.registry import agent_registry
from app.c2.agents.mock_agent import (
    MockAgentContext,
    MockAgentFactory,
)
from app.c2.config.settings import settings


class ParallelExecutionError(Exception):
    """Raised when parallel execution configuration is invalid."""


@dataclass
class ParallelExecutionResult:
    group_id: str
    mode: str
    status: str
    total_agents: int
    successful_agents: int
    failed_agents: int
    agent_results: list[dict[str, Any]]
    execution_order: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "mode": self.mode,
            "status": self.status,
            "total_agents": self.total_agents,
            "successful_agents": self.successful_agents,
            "failed_agents": self.failed_agents,
            "agent_results": self.agent_results,
            "execution_order": self.execution_order,
        }


class ParallelExecutor:

    def __init__(self, registry=None, max_workers=None):
        self.registry = registry or agent_registry
        self.max_workers = max_workers

    @staticmethod
    def _failed_result(
        agent_config: dict[str, Any],
        input_data: dict[str, Any],
        error: Exception,
    ) -> dict[str, Any]:

        timestamp = datetime.now(timezone.utc).isoformat()

        return {
            "execution_id": str(uuid4()),
            "demo": agent_config["demo"].strip().upper(),
            "agent_id": agent_config["agent_id"],
            "agent_name": agent_config.get(
                "component",
                agent_config["agent_id"],
            ),
            "status": "FAILED",
            "mock_execution": True,
            "started_at": timestamp,
            "completed_at": timestamp,
            "input_data": input_data,
            "output": {},
            "error": str(error),
            "retryable": False,
        }

    def _execute_agent(
        self,
        definition,
        agent_config: dict[str, Any],
        request_id: str | None,
        decision_id: str | None,
        workflow_id: str | None,
        initial_input: dict[str, Any],
    ) -> dict[str, Any]:

        agent = MockAgentFactory.create(definition)

        context = MockAgentContext(
            request_id=request_id,
            decision_id=decision_id,
            workflow_id=workflow_id,
            demo=agent_config["demo"],
            input_data=dict(initial_input),
        )

        result = agent.execute(context)
        result_data = result.to_dict()

        result_data.setdefault("retryable", False)

        return result_data

    def execute(
        self,
        group: dict[str, Any],
        request_id: str | None = None,
        decision_id: str | None = None,
        workflow_id: str | None = None,
        initial_input: dict[str, Any] | None = None,
    ) -> ParallelExecutionResult:

        if not isinstance(group, dict):
            raise ParallelExecutionError(
                "Execution group must be a dictionary."
            )

        group_id = group.get("group_id")

        if not group_id:
            raise ParallelExecutionError(
                "Execution group ID is missing."
            )

        mode = str(group.get("mode", "")).lower()

        if mode != "parallel":
            raise ParallelExecutionError(
                f"Group {group_id} is not parallel."
            )

        agents = group.get("agents")

        if not isinstance(agents, list) or not agents:
            raise ParallelExecutionError(
                f"Group {group_id} has no valid agents."
            )

        if not settings.enable_parallel_execution:
            raise ParallelExecutionError(
                "Parallel execution is disabled in settings."
            )

        # Resolve every agent before starting execution.
        definitions = []

        for agent_config in agents:

            if not isinstance(agent_config, dict):
                raise ParallelExecutionError(
                    f"Invalid agent configuration in {group_id}."
                )

            agent_id = agent_config.get("agent_id")
            demo = agent_config.get("demo")

            if not agent_id or not demo:
                raise ParallelExecutionError(
                    f"Missing agent ID or demo in {group_id}."
                )

            try:
                definition = self.registry.resolve_execution_agent(
                    demo,
                    agent_id,
                )
            except Exception as exc:
                raise ParallelExecutionError(
                    f"Cannot resolve {demo}/{agent_id}: {exc}"
                ) from exc

            definitions.append(definition)

        base_input = dict(initial_input or {})

        results = [None] * len(agents)

        workers = self.max_workers or len(agents)

        with ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix="care-compass-c2",
        ) as executor:

            futures: list[Future] = []

            for index, agent_config in enumerate(agents):

                future = executor.submit(
                    self._execute_agent,
                    definitions[index],
                    agent_config,
                    request_id,
                    decision_id,
                    workflow_id,
                    base_input,
                )

                futures.append(future)

            # Preserve original configuration order.
            for index, future in enumerate(futures):

                try:
                    results[index] = future.result()

                except Exception as exc:
                    results[index] = self._failed_result(
                        agents[index],
                        base_input,
                        exc,
                    )

        successful_agents = sum(
            1
            for result in results
            if result["status"] == "SUCCESS"
        )

        failed_agents = len(results) - successful_agents

        status = (
            "FAILED"
            if failed_agents
            else "SUCCESS"
        )

        execution_order = [
            f"{agent['demo']}/{agent['agent_id']}"
            for agent in agents
        ]

        return ParallelExecutionResult(
            group_id=group_id,
            mode="parallel",
            status=status,
            total_agents=len(agents),
            successful_agents=successful_agents,
            failed_agents=failed_agents,
            agent_results=results,
            execution_order=execution_order,
        )


parallel_executor = ParallelExecutor()
