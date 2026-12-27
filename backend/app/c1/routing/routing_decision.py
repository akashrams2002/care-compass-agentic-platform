
"""
Builds the final routing decision produced by C1.

C1 selects and validates the workflow and agent chain.
It does not execute agents. Execution belongs to C2.
"""

from copy import deepcopy
from uuid import uuid4
from datetime import datetime, timezone
from typing import Any, Optional

from app.c1.validation.agent_chain_validator import validate_agent_chain


def build_routing_decision(
    workflow_id: str,
    selected_chain: Any,
    classification: Optional[dict] = None,
    request_id: Optional[str] = None,
) -> dict:
    """
    Build a structured routing decision for downstream consumption.

    Args:
        workflow_id: Selected scenario ID, for example SCN3.
        selected_chain: Result returned by select_agent_chain().
        classification: Optional classification details from C1.
        request_id: Optional request ID. A UUID is generated if omitted.

    Returns:
        A structured routing decision dictionary.

    Important:
        This function validates and prepares the routing decision only.
        It never executes agents.
    """

    decision_id = str(uuid4())
    request_id = request_id or str(uuid4())
    classification = classification or {}

    base_result = {
        "decision_id": decision_id,
        "request_id": request_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "router": "C1",
        "status": "FAILED",
        "routing_ready": False,
        "execution_started": False,
        "workflow": {
            "workflow_id": workflow_id,
            "workflow_name": None,
            "workflow_demo": None,
            "description": None,
        },
        "classification": {
            "intent": classification.get("intent"),
            "domain": classification.get("domain"),
            "entities": deepcopy(classification.get("entities", {})),
            "confidence": classification.get("confidence"),
        },
        "agent_chain": {
            "total_agents": 0,
            "execution_groups": [],
        },
        "conditional_shared_services": {},
        "validation": {
            "validation_status": "FAILED",
            "validation_errors": [],
        },
        "handoff": {
            "target": "C2",
            "ready": False,
            "execution_permission": False,
        },
    }

    # Reject invalid workflow IDs and invalid chain input.
    if not isinstance(workflow_id, str) or not workflow_id.strip():
        base_result["validation"]["validation_errors"].append(
            "A valid workflow ID must be provided."
        )
        return base_result

    if not isinstance(selected_chain, dict):
        base_result["validation"]["validation_errors"].append(
            "Selected agent chain must be a dictionary."
        )
        return base_result

    try:
        validation_result = validate_agent_chain(
            workflow_id,
            selected_chain,
        )
    except Exception as exc:
        base_result["validation"]["validation_errors"].append(
            f"Agent-chain validation raised an error: {exc}"
        )
        return base_result

    if not isinstance(validation_result, dict):
        base_result["validation"]["validation_errors"].append(
            "Agent-chain validator returned an invalid result."
        )
        return base_result

    validation_status = validation_result.get(
        "validation_status",
        "FAILED",
    )

    validation_errors = validation_result.get(
        "validation_errors",
        [],
    )

    if not isinstance(validation_errors, list):
        validation_errors = [
            "Validator returned an invalid validation_errors value."
        ]

    base_result["validation"] = {
        "validation_status": validation_status,
        "validation_errors": deepcopy(validation_errors),
    }

    # Preserve workflow details from the selected chain.
    base_result["workflow"] = {
        "workflow_id": selected_chain.get("workflow_id", workflow_id),
        "workflow_name": selected_chain.get("workflow_name"),
        "workflow_demo": selected_chain.get("workflow_demo"),
        "description": selected_chain.get("description"),
    }

    # Preserve the selected agent chain.
    base_result["agent_chain"] = {
        "total_agents": selected_chain.get("total_agents", 0),
        "execution_groups": deepcopy(
            selected_chain.get("execution_groups", [])
        ),
    }

    # Preserve conditional shared services.
    base_result["conditional_shared_services"] = deepcopy(
        selected_chain.get("conditional_shared_services", {})
    )

    # A chain is ready only if validation explicitly succeeded
    # and the validator confirms routing readiness.
    routing_ready = (
        validation_status == "SUCCESS"
        and validation_result.get("routing_ready") is True
        and not validation_errors
    )

    if routing_ready:
        base_result["status"] = "READY_FOR_C2"
        base_result["routing_ready"] = True
        base_result["handoff"]["ready"] = True
    else:
        base_result["status"] = "VALIDATION_FAILED"
        base_result["routing_ready"] = False
        base_result["handoff"]["ready"] = False

        if not validation_errors:
            base_result["validation"]["validation_errors"].append(
                "The selected chain did not pass routing-readiness checks."
            )

    # C1 never executes agents or authorizes execution.
    base_result["execution_started"] = False
    base_result["handoff"]["execution_permission"] = False

    return base_result

