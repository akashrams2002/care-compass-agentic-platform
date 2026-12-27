from functools import lru_cache
from copy import deepcopy

from app.c1.graph.state import C1State

from app.c1.config.settings import CONFIDENCE_THRESHOLD

from app.c1.classification.intent_classifier import get_classifier
from app.c1.classification.prompts import CLASSIFICATION_PROMPT

from app.c1.routing.workflow_selector import select_workflow

from app.c1.routing.agent_selector import (
    select_agent_chain,
    AgentChainSelectionError,
)

from app.c1.routing.routing_decision import build_routing_decision

from app.c1.validation.output_validator import validate_routing_output


# =========================================================
# CLASSIFIER INSTANCE
# =========================================================

@lru_cache(maxsize=1)
def get_cached_classifier():
    return get_classifier()


# =========================================================
# HELPER: CONTROLLED FAILURE RESPONSE
# =========================================================

def _failure_response(
    status: str,
    message: str,
    route_outcome: str,
    clarification_required: bool = False,
) -> dict:
    """
    Creates a consistent response for unsuccessful C1 paths.
    """

    return {
        "status": status,
        "error_message": message,
        "route_outcome": route_outcome,
        "clarification_required": clarification_required,
        "clarification_message": (
            message if route_outcome == "CLARIFICATION_REQUIRED" else ""
        ),
        "fallback_message": (
            message if route_outcome == "FALLBACK" else ""
        ),
    }


# =========================================================
# NODE 1: CLASSIFICATION
# =========================================================

def classification_node(state: C1State) -> dict:
    """
    Classifies the incoming Care Compass request.

    Handles:
    - Empty input
    - Gemini/API failures
    - Invalid structured classification
    - Invalid confidence values
    """

    user_input = state.get("user_input", "")

    # -----------------------------------------------------
    # 1. Validate incoming request
    # -----------------------------------------------------

    if not isinstance(user_input, str) or not user_input.strip():

        return {
            "intent": "",
            "domain": "",
            "entities": {},
            "confidence": 0.0,
            **_failure_response(
                status="invalid_input",
                message="The incoming request is empty. Please provide a request.",
                route_outcome="REJECTED",
            ),
        }

    # -----------------------------------------------------
    # 2. Call classifier safely
    # -----------------------------------------------------

    try:
        prompt = CLASSIFICATION_PROMPT.format(
            user_input=user_input.strip()
        )

        classifier = get_cached_classifier()
        result = classifier.invoke(prompt)

    except Exception as error:

        return {
            "intent": "",
            "domain": "",
            "entities": {},
            "confidence": 0.0,
            **_failure_response(
                status="classification_error",
                message=(
                    "C1 could not classify the request because "
                    "the classification service failed. "
                    "Please try again later."
                ),
                route_outcome="ERROR",
            ),
            "internal_error": str(error),
        }

    # -----------------------------------------------------
    # 3. Validate classifier response
    # -----------------------------------------------------

    try:
        intent = result.intent
        domain = result.domain
        entities = result.entities
        confidence = result.confidence

    except Exception as error:

        return {
            "intent": "",
            "domain": "",
            "entities": {},
            "confidence": 0.0,
            **_failure_response(
                status="invalid_classification",
                message=(
                    "The classification service returned "
                    "an incomplete or invalid response."
                ),
                route_outcome="ERROR",
            ),
            "internal_error": str(error),
        }

    if not isinstance(intent, str) or not intent.strip():

        return {
            "intent": "",
            "domain": domain if isinstance(domain, str) else "",
            "entities": entities if isinstance(entities, dict) else {},
            "confidence": 0.0,
            **_failure_response(
                status="invalid_classification",
                message="The classifier did not return a valid intent.",
                route_outcome="CLARIFICATION_REQUIRED",
                clarification_required=True,
            ),
        }

    if not isinstance(domain, str) or not domain.strip():

        return {
            "intent": intent.strip(),
            "domain": "",
            "entities": entities if isinstance(entities, dict) else {},
            "confidence": 0.0,
            **_failure_response(
                status="invalid_classification",
                message="The request domain could not be identified.",
                route_outcome="CLARIFICATION_REQUIRED",
                clarification_required=True,
            ),
        }

    if (
        not isinstance(confidence, (int, float))
        or isinstance(confidence, bool)
        or not 0.0 <= confidence <= 1.0
    ):

        return {
            "intent": intent.strip(),
            "domain": domain.strip(),
            "entities": entities if isinstance(entities, dict) else {},
            "confidence": 0.0,
            **_failure_response(
                status="invalid_classification",
                message="The classifier returned an invalid confidence score.",
                route_outcome="ERROR",
            ),
        }

    if not isinstance(entities, dict):
        entities = {}

    # -----------------------------------------------------
    # 4. Successful classification
    # -----------------------------------------------------

    return {
        "intent": intent.strip(),
        "domain": domain.strip(),
        "entities": entities,
        "confidence": float(confidence),
        "status": "classified",
        "error_message": None,
        "route_outcome": "PENDING",
        "clarification_required": False,
        "clarification_message": "",
        "fallback_message": "",
    }


# =========================================================
# ROUTING: AFTER CLASSIFICATION
# =========================================================

def route_after_classification(state: C1State) -> str:
    """
    Decides whether classification can proceed.

    Every unsuccessful classification is sent to the
    routing-decision node so C1 returns a controlled result.
    """

    if state.get("status") != "classified":
        return "routing_decision"

    confidence = state.get("confidence", 0.0)

    if confidence < CONFIDENCE_THRESHOLD:
        return "routing_decision"

    return "workflow_selection"


# =========================================================
# NODE 2: WORKFLOW SELECTION
# =========================================================

def workflow_selection_node(state: C1State) -> dict:
    """
    Selects an approved workflow using the classified intent.

    An unmatched intent is treated as a fallback case.
    Configuration or unexpected errors are treated as errors.
    """

    confidence = state.get("confidence", 0.0)

    if confidence < CONFIDENCE_THRESHOLD:

        message = (
            f"Classification confidence {confidence:.2f} is below "
            f"the required threshold of {CONFIDENCE_THRESHOLD:.2f}. "
            "Please provide more details."
        )

        return {
            "selected_workflow": "",
            "workflow_name": "",
            "workflow_resources": [],
            **_failure_response(
                status="low_confidence",
                message=message,
                route_outcome="CLARIFICATION_REQUIRED",
                clarification_required=True,
            ),
        }

    try:
        workflow = select_workflow(
            domain=state["domain"],
            intent=state["intent"],
        )

    except Exception as error:

        return {
            "selected_workflow": "",
            "workflow_name": "",
            "workflow_resources": [],
            **_failure_response(
                status="workflow_selection_error",
                message=(
                    "C1 encountered an error while loading "
                    "or selecting an approved workflow."
                ),
                route_outcome="ERROR",
            ),
            "internal_error": str(error),
        }

    if workflow is None:

        message = (
            "The request does not match any of the currently "
            "configured Care Compass scenario workflows."
        )

        return {
            "selected_workflow": "",
            "workflow_name": "",
            "workflow_resources": [],
            **_failure_response(
                status="no_matching_workflow",
                message=message,
                route_outcome="FALLBACK",
            ),
        }

    # Validate the selected configuration before using it.
    if (
        not isinstance(workflow, dict)
        or not workflow.get("workflow_id")
        or not workflow.get("workflow_name")
        or not isinstance(workflow.get("resources"), list)
    ):

        return {
            "selected_workflow": "",
            "workflow_name": "",
            "workflow_resources": [],
            **_failure_response(
                status="invalid_workflow_configuration",
                message=(
                    "The selected workflow configuration "
                    "is incomplete or invalid."
                ),
                route_outcome="ERROR",
            ),
        }

    return {
        "selected_workflow": workflow["workflow_id"],
        "workflow_name": workflow["workflow_name"],
        "workflow_resources": workflow["resources"],
        "status": "workflow_selected",
        "error_message": None,
        "route_outcome": "PENDING",
        "clarification_required": False,
        "clarification_message": "",
        "fallback_message": "",
    }


# =========================================================
# ROUTING: AFTER WORKFLOW SELECTION
# =========================================================

def route_after_workflow_selection(state: C1State) -> str:
    """
    Continues only when an approved workflow is selected.
    """

    if state.get("selected_workflow"):
        return "agent_chain_selection"

    return "routing_decision"


# =========================================================
# NODE 3: AGENT CHAIN SELECTION
# =========================================================

def agent_chain_selection_node(state: C1State) -> dict:
    """
    Selects the configured agent chain.

    C1 prepares routing metadata for C2.
    It does not execute the agents.
    """

    workflow_id = state.get("selected_workflow")

    if not workflow_id:

        error_message = (
            "No selected workflow is available "
            "for agent-chain selection."
        )

        return {
            "selected_agent_chain": [],
            "total_agents": 0,
            "conditional_shared_services": {},
            "agent_selection_status": "failed",
            "agent_selection_error": error_message,
            **_failure_response(
                status="agent_selection_failed",
                message=error_message,
                route_outcome="ERROR",
            ),
            "routing_output": {},
        }

    try:
        result = select_agent_chain(workflow_id)

        routing_output = {
            "request_id": state.get("request_id"),
            "user_input": state.get("user_input"),
            "intent": state.get("intent"),
            "domain": state.get("domain"),
            "entities": state.get("entities", {}),
            "confidence": state.get("confidence"),
            "workflow_id": result["workflow_id"],
            "workflow_name": result["workflow_name"],
            "workflow_demo": result.get("workflow_demo"),
            "workflow_resources": state.get("workflow_resources", []),
            "description": result.get("description"),
            "execution_groups": result["execution_groups"],
            "total_agents": result["total_agents"],
            "conditional_shared_services": (
                result["conditional_shared_services"]
            ),
            "configuration_status": result["configuration_status"],
            "routing_ready": False,
            "validation_status": "PENDING",
            "validation_errors": [],
            "execution_started": False,
        }

        return {
            "selected_agent_chain": result["execution_groups"],
            "total_agents": result["total_agents"],
            "conditional_shared_services": (
                result["conditional_shared_services"]
            ),
            "agent_selection_status": "success",
            "agent_selection_error": "",
            "status": "routing_pending_validation",
            "error_message": None,
            "route_outcome": "PENDING",
            "clarification_required": False,
            "clarification_message": "",
            "fallback_message": "",
            "routing_output": routing_output,
        }

    except Exception as error:

        error_message = (
            "C1 could not select the configured agent chain. "
            "The request will not be forwarded to C2."
        )

        return {
            "selected_agent_chain": [],
            "total_agents": 0,
            "conditional_shared_services": {},
            "agent_selection_status": "failed",
            "agent_selection_error": str(error),
            **_failure_response(
                status="agent_selection_failed",
                message=error_message,
                route_outcome="ERROR",
            ),
            "routing_output": {},
        }


# =========================================================
# NODE 4: OUTPUT VALIDATION
# =========================================================

def output_validation_node(state: C1State) -> dict:
    """
    Validates the complete routing output.

    Routing can become ready only after deterministic
    validation succeeds.
    """

    routing_output = state.get("routing_output", {})

    if state.get("agent_selection_status") != "success":

        errors = [
            "Agent-chain selection did not complete successfully."
        ]

        failed_output = dict(routing_output)
        failed_output.update({
            "routing_ready": False,
            "validation_status": "FAILED",
            "validation_errors": errors,
            "execution_started": False,
        })

        return {
            "validation_status": "failed",
            "validation_errors": errors,
            "status": "routing_validation_failed",
            "error_message": errors[0],
            "route_outcome": "ERROR",
            "clarification_required": False,
            "routing_output": failed_output,
        }

    try:
        errors = validate_routing_output(state)

    except Exception as error:

        errors = [
            "An unexpected error occurred during routing validation."
        ]

        failed_output = dict(routing_output)
        failed_output.update({
            "routing_ready": False,
            "validation_status": "FAILED",
            "validation_errors": errors,
            "execution_started": False,
        })

        return {
            "validation_status": "failed",
            "validation_errors": errors,
            "status": "routing_validation_error",
            "error_message": errors[0],
            "route_outcome": "ERROR",
            "clarification_required": False,
            "routing_output": failed_output,
            "internal_error": str(error),
        }

    if errors:

        failed_output = dict(routing_output)
        failed_output.update({
            "routing_ready": False,
            "validation_status": "FAILED",
            "validation_errors": errors,
            "execution_started": False,
        })

        return {
            "validation_status": "failed",
            "validation_errors": errors,
            "status": "routing_validation_failed",
            "error_message": "Routing output validation failed.",
            "route_outcome": "ERROR",
            "clarification_required": False,
            "routing_output": failed_output,
        }

    final_routing_output = dict(routing_output)
    final_routing_output.update({
        "routing_ready": True,
        "validation_status": "SUCCESS",
        "validation_errors": [],
        "execution_started": False,
    })

    return {
        "validation_status": "success",
        "validation_errors": [],
        "status": "routing_ready",
        "error_message": None,
        "route_outcome": "READY_FOR_C2",
        "clarification_required": False,
        "routing_output": final_routing_output,
    }


# =========================================================
# NODE 5: ROUTING DECISION / C2 HANDOFF
# =========================================================

def routing_decision_node(state: C1State) -> dict:
    """
    Builds a final structured routing decision.

    This node runs for both successful and unsuccessful
    requests, so every request gets a controlled outcome.

    C1 prepares the C2 handoff but does not call C2.
    """

    workflow_id = state.get("selected_workflow", "")
    routing_output = state.get("routing_output", {})

    classification = {
        "intent": state.get("intent"),
        "domain": state.get("domain"),
        "entities": deepcopy(state.get("entities", {})),
        "confidence": state.get("confidence"),
    }

    selected_chain = {}

    if isinstance(routing_output, dict) and routing_output:

        selected_chain = {
            "workflow_id": routing_output.get("workflow_id"),
            "workflow_name": routing_output.get("workflow_name"),
            "workflow_demo": routing_output.get("workflow_demo"),
            "description": routing_output.get("description"),
            "execution_groups": deepcopy(
                routing_output.get("execution_groups", [])
            ),
            "total_agents": routing_output.get("total_agents"),
            "conditional_shared_services": deepcopy(
                routing_output.get("conditional_shared_services", {})
            ),
            "configuration_status": routing_output.get(
                "configuration_status"
            ),
        }

    try:
        decision = build_routing_decision(
            workflow_id=workflow_id,
            selected_chain=selected_chain,
            classification=classification,
            request_id=state.get("request_id"),
        )

    except Exception as error:

        decision = {
            "decision_id": None,
            "request_id": state.get("request_id"),
            "router": "C1",
            "status": "FAILED",
            "routing_ready": False,
            "execution_started": False,
            "workflow": {
                "workflow_id": workflow_id or None,
                "workflow_name": state.get("workflow_name"),
            },
            "classification": classification,
            "agent_chain": {
                "total_agents": 0,
                "execution_groups": [],
            },
            "validation": {
                "validation_status": "FAILED",
                "validation_errors": [
                    "C1 could not construct the routing decision."
                ],
            },
            "handoff": {
                "target": "C2",
                "ready": False,
                "execution_permission": False,
            },
            "internal_error": str(error),
        }

    # -----------------------------------------------------
    # Ensure output validation is an independent gate.
    # -----------------------------------------------------

    if state.get("validation_status") != "success":

        decision["status"] = "VALIDATION_FAILED"
        decision["routing_ready"] = False
        decision["handoff"]["ready"] = False
        decision["validation"]["validation_status"] = "FAILED"

        validation_errors = list(
            state.get("validation_errors", [])
        )

        if not validation_errors:
            validation_errors = [
                state.get(
                    "error_message",
                    "C1 validation did not succeed."
                )
            ]

        for error in validation_errors:
            if error not in decision["validation"]["validation_errors"]:
                decision["validation"]["validation_errors"].append(error)

    # -----------------------------------------------------
    # C1 must never authorize or start execution.
    # -----------------------------------------------------

    decision["execution_started"] = False
    decision["handoff"]["execution_permission"] = False

    routing_ready = (
        decision.get("routing_ready") is True
        and state.get("validation_status") == "success"
    )

    if routing_ready:

        decision["status"] = "READY_FOR_C2"
        decision["handoff"]["ready"] = True

        route_outcome = "READY_FOR_C2"
        decision_status = "READY_FOR_C2"

    else:

        decision["routing_ready"] = False
        decision["handoff"]["ready"] = False

        route_outcome = state.get("route_outcome", "ERROR")

        if route_outcome in ("PENDING", "", None):
            route_outcome = "ERROR"

        decision_status = "NOT_READY"

    return {
        "routing_decision": decision,
        "routing_decision_status": decision_status,
        "route_outcome": route_outcome,
    }
