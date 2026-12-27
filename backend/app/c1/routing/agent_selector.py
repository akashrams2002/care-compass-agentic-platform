
import json
from pathlib import Path
from typing import Any


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"

AGENT_REGISTRY_FILE = CONFIG_DIR / "agent_registry.json"
AGENT_CHAINS_FILE = CONFIG_DIR / "agent_chains.json"

VALID_EXECUTION_MODES = {"parallel", "sequential"}


# ---------------------------------------------------------
# Exceptions
# ---------------------------------------------------------

class AgentRegistryError(Exception):
    """Raised when an agent registry or chain configuration is invalid."""


class AgentChainSelectionError(Exception):
    """Raised when an agent chain cannot be selected."""


# ---------------------------------------------------------
# JSON loading
# ---------------------------------------------------------

def _load_json_file(file_path: Path, description: str) -> dict[str, Any]:
    if not file_path.exists():
        raise AgentRegistryError(
            f"{description} file not found: {file_path}"
        )

    try:
        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

    except json.JSONDecodeError as exc:
        raise AgentRegistryError(
            f"Invalid JSON in {description}: {exc}"
        ) from exc

    except OSError as exc:
        raise AgentRegistryError(
            f"Unable to read {description}: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise AgentRegistryError(
            f"{description} must contain a JSON object."
        )

    return data


# ---------------------------------------------------------
# Agent registry
# ---------------------------------------------------------

def load_agent_registry() -> dict[str, Any]:
    """
    Load the master agent registry.

    Expected structure:
    {
        "agents": [...],
        "future_scope": [...],
        "orchestration_components": [...]
    }
    """

    registry = _load_json_file(
        AGENT_REGISTRY_FILE,
        "Agent registry"
    )

    agents = registry.get("agents")

    if not isinstance(agents, list):
        raise AgentRegistryError(
            "agent_registry.json must contain an 'agents' list."
        )

    agent_lookup = {}

    for index, agent in enumerate(agents, start=1):

        if not isinstance(agent, dict):
            raise AgentRegistryError(
                f"Agent entry {index} must be a JSON object."
            )

        agent_id = agent.get("agent_id")
        demo = agent.get("demo")

        if not isinstance(agent_id, str) or not agent_id.strip():
            raise AgentRegistryError(
                f"Agent entry {index} has an invalid agent_id."
            )

        if not isinstance(demo, str) or not demo.strip():
            raise AgentRegistryError(
                f"Agent '{agent_id}' has an invalid demo."
            )

        key = (demo.upper(), agent_id.upper())

        if key in agent_lookup:
            raise AgentRegistryError(
                f"Duplicate agent in registry: {demo}/{agent_id}"
            )

        agent_lookup[key] = agent

    return {
        "raw": registry,
        "agent_lookup": agent_lookup
    }


# ---------------------------------------------------------
# Agent-chain configuration
# ---------------------------------------------------------

def load_agent_chain_config() -> dict[str, Any]:
    """
    Load workflow execution groups and conditional shared services.

    Expected structure:
    {
        "workflows": {...},
        "conditional_shared_services": {...},
        "configuration_status": "..."
    }
    """

    config = _load_json_file(
        AGENT_CHAINS_FILE,
        "Agent-chain configuration"
    )

    workflows = config.get("workflows")
    shared_services = config.get("conditional_shared_services")

    if not isinstance(workflows, dict):
        raise AgentRegistryError(
            "agent_chains.json must contain a 'workflows' object."
        )

    if not isinstance(shared_services, dict):
        raise AgentRegistryError(
            "agent_chains.json must contain a "
            "'conditional_shared_services' object."
        )

    return config


# ---------------------------------------------------------
# Workflow validation
# ---------------------------------------------------------

def _validate_workflow(
    workflow_id: str,
    workflow: dict[str, Any],
    agent_lookup: dict[tuple[str, str], dict[str, Any]]
) -> list[dict[str, Any]]:

    if not isinstance(workflow, dict):
        raise AgentRegistryError(
            f"{workflow_id}: workflow must be an object."
        )

    execution_groups = workflow.get("execution_groups")

    if not isinstance(execution_groups, list) or not execution_groups:
        raise AgentRegistryError(
            f"{workflow_id}: execution_groups must be a non-empty list."
        )

    validated_groups = []
    seen_group_ids = set()
    total_agents_seen = set()

    for group_index, group in enumerate(execution_groups, start=1):

        if not isinstance(group, dict):
            raise AgentRegistryError(
                f"{workflow_id}: group {group_index} must be an object."
            )

        group_id = group.get("group_id")
        mode = group.get("mode")
        agents = group.get("agents")

        if not isinstance(group_id, str) or not group_id.strip():
            raise AgentRegistryError(
                f"{workflow_id}: group {group_index} has an invalid group_id."
            )

        if group_id in seen_group_ids:
            raise AgentRegistryError(
                f"{workflow_id}: duplicate group_id '{group_id}'."
            )

        seen_group_ids.add(group_id)

        if not isinstance(mode, str) or mode.lower() not in VALID_EXECUTION_MODES:
            raise AgentRegistryError(
                f"{workflow_id}/{group_id}: invalid execution mode '{mode}'."
            )

        if not isinstance(agents, list) or not agents:
            raise AgentRegistryError(
                f"{workflow_id}/{group_id}: agents must be a non-empty list."
            )

        selected_agents = []
        seen_in_group = set()

        for agent_index, agent_ref in enumerate(agents, start=1):

            if not isinstance(agent_ref, dict):
                raise AgentRegistryError(
                    f"{workflow_id}/{group_id}: "
                    f"agent {agent_index} must be an object."
                )

            agent_id = agent_ref.get("agent_id")
            demo = agent_ref.get("demo")

            if not isinstance(agent_id, str) or not agent_id.strip():
                raise AgentRegistryError(
                    f"{workflow_id}/{group_id}: invalid agent_id."
                )

            if not isinstance(demo, str) or not demo.strip():
                raise AgentRegistryError(
                    f"{workflow_id}/{group_id}/{agent_id}: invalid demo."
                )

            key = (demo.upper(), agent_id.upper())

            if key in seen_in_group:
                raise AgentRegistryError(
                    f"{workflow_id}/{group_id}: duplicate agent "
                    f"'{demo}/{agent_id}'."
                )

            if key not in agent_lookup:
                raise AgentRegistryError(
                    f"{workflow_id}/{group_id}: agent "
                    f"'{demo}/{agent_id}' does not exist in agent_registry.json."
                )

            seen_in_group.add(key)
            total_agents_seen.add(key)

            registry_agent = agent_lookup[key]

            selected_agents.append({
                "demo": registry_agent["demo"],
                "agent_id": registry_agent["agent_id"],
                "component": registry_agent.get("component", ""),
                "component_type": registry_agent.get(
                    "component_type", ""
                ),
                "responsibility": registry_agent.get(
                    "responsibility", ""
                )
            })

        validated_groups.append({
            "group_id": group_id,
            "mode": mode.lower(),
            "agents": selected_agents
        })

    return validated_groups


# ---------------------------------------------------------
# Conditional shared services
# ---------------------------------------------------------

def get_conditional_shared_services() -> dict[str, Any]:
    """
    Return shared services separately.

    These services are not automatically added to a workflow.
    They are available for conditional invocation by C2.
    """

    config = load_agent_chain_config()
    services = config["conditional_shared_services"]

    for service_id, service in services.items():

        if not isinstance(service, dict):
            raise AgentRegistryError(
                f"Shared service '{service_id}' must be an object."
            )

        if not isinstance(service.get("demo"), str):
            raise AgentRegistryError(
                f"Shared service '{service_id}' has an invalid demo."
            )

        if not isinstance(service.get("component"), str):
            raise AgentRegistryError(
                f"Shared service '{service_id}' has an invalid component."
            )

        invoke_when = service.get("invoke_when")

        if not isinstance(invoke_when, list) or not invoke_when:
            raise AgentRegistryError(
                f"Shared service '{service_id}' must have "
                "a non-empty invoke_when list."
            )

    return services


# ---------------------------------------------------------
# Agent Chain Selection
# ---------------------------------------------------------

def select_agent_chain(workflow_id: str) -> dict[str, Any]:
    """
    Select the configured agent chain for a workflow.

    Example:
        select_agent_chain("SCN3")

    Returns workflow details, execution groups, agent metadata,
    total agent count, conditional shared services and config status.

    This function selects the chain only. It does not execute agents.
    """

    if not isinstance(workflow_id, str) or not workflow_id.strip():
        raise AgentChainSelectionError(
            "A valid workflow_id must be provided."
        )

    workflow_id = workflow_id.strip().upper()

    try:
        chain_config = load_agent_chain_config()
        registry_data = load_agent_registry()

        workflows = chain_config["workflows"]
        agent_lookup = registry_data["agent_lookup"]

        if workflow_id not in workflows:
            available = ", ".join(sorted(workflows.keys()))

            raise AgentChainSelectionError(
                f"No agent chain is configured for '{workflow_id}'. "
                f"Available workflows: {available}."
            )

        workflow = workflows[workflow_id]

        execution_groups = _validate_workflow(
            workflow_id,
            workflow,
            agent_lookup
        )

        total_agents = sum(
            len(group["agents"])
            for group in execution_groups
        )

        return {
            "workflow_id": workflow_id,
            "workflow_name": workflow.get("workflow_name", ""),
            "workflow_demo": workflow.get("demo", ""),
            "description": workflow.get("description", ""),
            "execution_groups": execution_groups,
            "total_agents": total_agents,
            "conditional_shared_services":
                chain_config["conditional_shared_services"],
            "configuration_status": chain_config.get(
                "configuration_status",
                "UNKNOWN"
            )
        }

    except AgentChainSelectionError:
        raise

    except AgentRegistryError as exc:
        raise AgentChainSelectionError(str(exc)) from exc


# ---------------------------------------------------------
# List configured workflows
# ---------------------------------------------------------

def list_configured_workflows() -> list[dict[str, str]]:
    """Return all configured workflow IDs and names."""

    config = load_agent_chain_config()

    return [
        {
            "workflow_id": workflow_id,
            "workflow_name": workflow.get("workflow_name", "")
        }
        for workflow_id, workflow in config["workflows"].items()
    ]

