
from app.c2.models.schemas import C1HandoffSchema


def build_execution_plan(
    handoff: C1HandoffSchema,
) -> dict:

    execution_groups = []

    for index, group in enumerate(
        handoff.agent_chain.execution_groups,
        start=1
    ):

        agents = []

        for agent in group.agents:

            agents.append({
                "agent_id": agent.agent_id,
                "demo": agent.demo,
                "component": agent.component,
                "component_type": agent.component_type,
                "responsibility": agent.responsibility,
                "execution_status": "PENDING",
            })

        execution_groups.append({

            "group_number": index,

            "group_id": group.group_id,

            "execution_mode": group.mode,

            "agents": agents,

            "group_status": "PENDING",

        })

    return {

        "request_id": handoff.request_id,

        "workflow_id": handoff.workflow.workflow_id,

        "workflow_name": handoff.workflow.workflow_name,

        "total_agents": handoff.agent_chain.total_agents,

        "total_groups": len(execution_groups),

        "execution_groups": execution_groups,

        "plan_status": "READY",

    }

