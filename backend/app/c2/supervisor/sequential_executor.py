
from dataclasses import dataclass
from typing import Any

from app.c2.agents.registry import agent_registry
from app.c2.agents.mock_agent import (
    MockAgentContext,
    MockAgentFactory,
)


class SequentialExecutionError(Exception):
    """Raised when sequential execution configuration is invalid."""


@dataclass
class SequentialExecutionResult:

    group_id: str
    mode: str
    status: str
    total_agents: int
    successful_agents: int
    failed_agents: int
    agent_results: list[dict[str, Any]]
    execution_order: list[str]
    stopped_at: str | None = None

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
            "stopped_at": self.stopped_at,
        }


class SequentialExecutor:

    def __init__(self, registry=None):
        self.registry = registry or agent_registry

    def execute(
        self,
        group: dict[str, Any],
        request_id: str | None = None,
        decision_id: str | None = None,
        workflow_id: str | None = None,
        initial_input: dict[str, Any] | None = None,
    ) -> SequentialExecutionResult:

        if not isinstance(group, dict):
            raise SequentialExecutionError(
                "Execution group must be a dictionary."
            )

        group_id = group.get("group_id")

        if not group_id:
            raise SequentialExecutionError(
                "Execution group ID is missing."
            )

        mode = str(group.get("mode", "")).lower()

        if mode != "sequential":
            raise SequentialExecutionError(
                f"Group {group_id} is not sequential."
            )

        agents = group.get("agents")

        if not isinstance(agents, list) or not agents:
            raise SequentialExecutionError(
                f"Group {group_id} has no valid agents."
            )

        if initial_input is not None and not isinstance(initial_input, dict):
            raise SequentialExecutionError(
                "Initial input must be a dictionary."
            )

        # Resolve and validate every reference before executing
        # anything. Unknown or non-executable references must raise.
        resolved_agents = []

        for agent_config in agents:

            if not isinstance(agent_config, dict):
                raise SequentialExecutionError(
                    f"Invalid agent configuration in {group_id}."
                )

            agent_id = agent_config.get("agent_id")
            demo = agent_config.get("demo")

            if not agent_id or not demo:
                raise SequentialExecutionError(
                    f"Missing agent ID or demo in {group_id}."
                )

            definition = self.registry.resolve_execution_agent(
                demo,
                agent_id,
            )

            resolved_agents.append(
                (agent_config, definition)
            )

        results = []
        execution_order = []

        successful_agents = 0
        failed_agents = 0
        stopped_at = None

        base_input = dict(initial_input or {})

        # Retain outputs already supplied by the supervisor when
        # resuming a sequential group after a retry.
        previous_agent_outputs = list(
            base_input.get("previous_agent_results", [])
        )

        for agent_config, definition in resolved_agents:

            agent_id = agent_config["agent_id"]
            demo = agent_config["demo"]

            agent_input = {
                **base_input,
                "previous_agent_results": list(
                    previous_agent_outputs
                ),
            }

            agent = MockAgentFactory.create(definition)

            context = MockAgentContext(
                request_id=request_id,
                decision_id=decision_id,
                workflow_id=workflow_id,
                demo=demo,
                input_data=agent_input,
            )

            result = agent.execute(context)

            result_data = result.to_dict()

            result_data.setdefault("retryable", False)

            results.append(result_data)

            execution_order.append(
                f"{demo}/{agent_id}"
            )

            if result.status == "SUCCESS":

                successful_agents += 1

                previous_agent_outputs.append({
                    "demo": demo,
                    "agent_id": agent_id,
                    "agent_name": result.agent_name,
                    "status": result.status,
                    "output": result.output,
                })

            else:

                failed_agents += 1
                stopped_at = f"{demo}/{agent_id}"

                # Stop dependent sequential execution after failure.
                break

        if failed_agents > 0:
            status = "FAILED"

        elif successful_agents == len(agents):
            status = "SUCCESS"

        else:
            status = "INCOMPLETE"

        return SequentialExecutionResult(
            group_id=group_id,
            mode="sequential",
            status=status,
            total_agents=len(agents),
            successful_agents=successful_agents,
            failed_agents=failed_agents,
            agent_results=results,
            execution_order=execution_order,
            stopped_at=stopped_at,
        )


sequential_executor = SequentialExecutor()
