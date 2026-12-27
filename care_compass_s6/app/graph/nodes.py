
from copy import deepcopy
from typing import Any
from uuid import uuid4

from app.graph.state import S6State
from app.agents.query_classifier import QueryClassifier

from app.services.authorization_service import (
    get_authorization_service,
)
from app.services.memory_service import get_memory_service
from app.services.retrieval_service import get_retrieval_service
from app.services.synthesis_service import get_synthesis_service
from app.services.evidence_service import get_evidence_service


# =====================================================
# 1. PROTECTED FIELD REDACTION
# =====================================================

def _redact_fields(
    value: Any,
    protected_fields: list[str],
) -> Any:
    """Recursively redacts fields protected by C3."""

    protected = {
        field.lower()
        for field in protected_fields
    }

    if isinstance(value, dict):
        return {
            key: (
                "[REDACTED]"
                if key.lower() in protected
                else _redact_fields(item, protected_fields)
            )
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            _redact_fields(item, protected_fields)
            for item in value
        ]

    return deepcopy(value)


# =====================================================
# 2. INPUT VALIDATION NODE
# =====================================================

def input_validation_node(state: S6State) -> dict[str, Any]:

    user_query = state.get("user_query", "")
    user_id = state.get("user_id", "")
    user_role = state.get("user_role", "")

    if not isinstance(user_query, str) or not user_query.strip():
        return {
            "execution_status": "failed",
            "error_code": "INVALID_QUERY",
            "error_message": "Operator query cannot be empty.",
        }

    if not isinstance(user_id, str) or not user_id.strip():
        return {
            "execution_status": "failed",
            "error_code": "MISSING_USER_ID",
            "error_message": "User identity is required.",
        }

    if not isinstance(user_role, str) or not user_role.strip():
        return {
            "execution_status": "failed",
            "error_code": "MISSING_USER_ROLE",
            "error_message": "User role is required.",
        }

    if not isinstance(state.get("request_context", {}), dict):
        return {
            "execution_status": "failed",
            "error_code": "INVALID_REQUEST_CONTEXT",
            "error_message": "Request context must be a dictionary.",
        }

    agent_outputs = state.get("agent_outputs", [])

    if not isinstance(agent_outputs, list):
        return {
            "execution_status": "failed",
            "error_code": "INVALID_AGENT_OUTPUTS",
            "error_message": "Agent outputs must be a list.",
        }

    if not all(isinstance(item, dict) for item in agent_outputs):
        return {
            "execution_status": "failed",
            "error_code": "INVALID_AGENT_OUTPUT",
            "error_message": "Every agent output must be a dictionary.",
        }

    integration_metadata = state.get(
        "integration_metadata", {}
    )

    if not isinstance(integration_metadata, dict):
        return {
            "execution_status": "failed",
            "error_code": "INVALID_INTEGRATION_METADATA",
            "error_message": "Integration metadata must be a dictionary.",
        }

    return {
        "request_id": state.get("request_id") or str(uuid4()),
        "execution_status": "running",
        "error_code": "",
        "error_message": "",
        "agent_outputs": agent_outputs,
        "integration_metadata": integration_metadata,
        "processing_metadata": {
            "component": "S6",
            "stage": "input_validation",
            "received_agent_outputs": len(agent_outputs),
        },
    }


# =====================================================
# 3. QUERY CLASSIFICATION NODE
# =====================================================

def query_classification_node(state: S6State) -> dict[str, Any]:

    try:
        classifier = QueryClassifier()

        result = classifier.classify(
            state["user_query"]
        )

        return {
            "query_type": result.query_type.value,
            "query_intent": result.query_intent,
            "query_entities": result.query_entities,
            "classification_confidence": result.confidence,
            "clarification_required": result.clarification_required,
            "clarification_message": (
                result.clarification_message or ""
            ),
            "processing_metadata": {
                **state.get("processing_metadata", {}),
                "stage": "query_classification",
            },
        }

    except Exception:
        return {
            "execution_status": "failed",
            "error_code": "CLASSIFICATION_FAILED",
            "error_message": "Query classification failed.",
        }


# =====================================================
# 4. AUTHORIZATION NODE - C3
# =====================================================

def authorization_node(state: S6State) -> dict[str, Any]:
    """
    Authorizes access to operational information.

    Missing requested scope results in DENY.
    """

    try:
        request_context = state.get(
            "request_context", {}
        )

        requested_scope = request_context.get(
            "requested_scope"
        )

        if (
            not isinstance(requested_scope, list)
            or not requested_scope
            or not all(
                isinstance(item, str) and item.strip()
                for item in requested_scope
            )
        ):
            return {
                "authorization_decision": "DENY",
                "authorization_status": "denied",
                "permitted_scope": [],
                "redacted_fields": [],
                "policy_reason": "A valid requested data scope is required.",
                "policy_version": "unknown",
            }

        service = get_authorization_service()

        result = service.authorize(
            user_id=state["user_id"],
            user_role=state["user_role"],
            action="read_operational_data",
            requested_scope=requested_scope,
        )

        return {
            **result.to_dict(),
            "processing_metadata": {
                **state.get("processing_metadata", {}),
                "stage": "authorization",
            },
        }

    except Exception:
        return {
            "authorization_decision": "DENY",
            "authorization_status": "denied",
            "permitted_scope": [],
            "redacted_fields": [],
            "policy_reason": "Authorization service unavailable.",
            "policy_version": "unknown",
            "execution_status": "failed",
            "error_code": "AUTHORIZATION_SERVICE_ERROR",
            "error_message": "Unable to verify authorization.",
        }


# =====================================================
# 5. MEMORY RETRIEVAL NODE - C4
# =====================================================

def memory_retrieval_node(state: S6State) -> dict[str, Any]:
    """
    Retrieves case memory only after a separate C3
    memory-access authorization decision.
    """

    case_id = state.get("case_id")
    workflow_id = state.get("workflow_id")

    if not case_id or not workflow_id:
        return {
            "memory_context": {},
            "memory_references": [],
            "memory_retrieval_status": "not_requested",
        }

    if state.get("authorization_decision") != "ALLOW":
        return {
            "memory_context": {},
            "memory_references": [],
            "memory_retrieval_status": "denied",
        }

    try:
        authorization_service = get_authorization_service()

        memory_authorization = authorization_service.authorize(
            user_id=state["user_id"],
            user_role=state["user_role"],
            action="read_case_memory",
            requested_scope=["case_memory"],
        )

        if not memory_authorization.allowed:
            return {
                "memory_context": {},
                "memory_references": [],
                "memory_retrieval_status": "denied",
            }

        service = get_memory_service()

        result = service.retrieve_memory(
            case_id=case_id,
            workflow_id=workflow_id,
            authorized=True,
        )

        return {
            "memory_context": result.get(
                "memory_context", {}
            ),
            "memory_references": result.get(
                "memory_references", []
            ),
            "memory_retrieval_status": result.get(
                "status", "unknown"
            ),
        }

    except Exception:
        return {
            "memory_context": {},
            "memory_references": [],
            "memory_retrieval_status": "error",
        }


# =====================================================
# 6. OPERATIONAL DATA RETRIEVAL NODE
# =====================================================

def data_retrieval_node(state: S6State) -> dict[str, Any]:
    """
    Retrieves authorized operational records and
    applies C3 protected-field redaction.

    C2 agent outputs remain separate from database/API
    records and are not treated as evidence sources.
    """

    if state.get("authorization_decision") != "ALLOW":
        return {
            "retrieved_records": [],
            "retrieval_sources": [],
            "retrieval_status": "denied",
            "retrieval_error": "Access was not authorized.",
        }

    try:
        service = get_retrieval_service()

        result = service.retrieve(
            query=state["user_query"],
            query_entities=state.get("query_entities", {}),
            permitted_scope=state.get("permitted_scope", []),
            authorization_decision=state.get(
                "authorization_decision", "DENY"
            ),
        )

        protected_fields = state.get(
            "redacted_fields", []
        )

        records = _redact_fields(
            result.get("retrieved_records", []),
            protected_fields,
        )

        sources = _redact_fields(
            result.get("retrieval_sources", []),
            protected_fields,
        )

        retrieval_status = result.get(
            "status", "unknown"
        )

        retrieval_error = result.get("error") or ""

        # C2 outputs can provide contextual input for synthesis
        # even when no operational database records are found.
        if not records and state.get("agent_outputs"):
            if retrieval_status in ("not_found", "empty", "success"):
                retrieval_status = "agent_context_available"

        return {
            "retrieved_records": records,
            "retrieval_sources": sources,
            "retrieval_status": retrieval_status,
            "retrieval_error": retrieval_error,
        }

    except Exception:
        # Retrieval failure does not silently become a successful
        # database retrieval. Synthesis may still use C2 outputs,
        # but the failure is disclosed as a limitation.
        if state.get("agent_outputs"):
            return {
                "retrieved_records": [],
                "retrieval_sources": [],
                "retrieval_status": "agent_context_available",
                "retrieval_error": "Operational data retrieval failed.",
            }

        return {
            "retrieved_records": [],
            "retrieval_sources": [],
            "retrieval_status": "error",
            "retrieval_error": "Operational retrieval failed.",
        }


# =====================================================
# 7. INFORMATION SYNTHESIS NODE
# =====================================================

def synthesis_node(state: S6State) -> dict[str, Any]:
    """
    Generates a response using authorized operational
    records, approved memory and C2 agent outputs.
    """

    if state.get("authorization_decision") != "ALLOW":
        return {
            "synthesis_status": "denied",
            "synthesized_answer": "",
            "limitations": [
                "Operational information access was denied."
            ],
        }

    agent_outputs = state.get("agent_outputs", [])
    retrieved_records = state.get("retrieved_records", [])
    retrieval_sources = state.get("retrieval_sources", [])

    if not retrieved_records and not agent_outputs:
        return {
            "synthesis_status": "insufficient_data",
            "synthesized_answer": (
                "Insufficient authorized operational information "
                "is available to answer this request."
            ),
            "limitations": [
                state.get("retrieval_error")
                or "No operational records or C2 agent outputs were available."
            ],
        }

    try:
        service = get_synthesis_service()

        synthesis_arguments = {
            "user_query": state["user_query"],
            "query_type": state.get("query_type", "unknown"),
            "retrieved_records": retrieved_records,
            "evidence_sources": retrieval_sources,
            "memory_context": state.get(
                "memory_context", {}
            ),
        }

        # Preserve compatibility with existing synthesis mocks
        # and integrations when no C2 outputs are supplied.
        if agent_outputs:
            synthesis_arguments["agent_outputs"] = agent_outputs

        result = service.synthesize(
            **synthesis_arguments
        )

        limitations = list(
            result.get("limitations", [])
        )

        integration_metadata = state.get(
            "integration_metadata", {}
        )

        if state.get("retrieval_error"):
            retrieval_note = (
                "Operational database/API retrieval reported a limitation: "
                + str(state["retrieval_error"])
            )

            if retrieval_note not in limitations:
                limitations.append(retrieval_note)

        if integration_metadata.get("contains_mock_data"):
            mock_note = (
                "C2 integration metadata indicates that one or more "
                "specialist-agent outputs are simulated."
            )

            if mock_note not in limitations:
                limitations.append(mock_note)

        return {
            "synthesized_answer": result.get("summary", ""),
            "key_facts": result.get("key_facts", []),
            "operational_status": result.get(
                "operational_status", "unknown"
            ),
            "identified_risks": result.get(
                "identified_risks", []
            ),
            "recommendations": result.get(
                "recommendations", []
            ),
            "limitations": limitations,
            "evidence_sources": result.get(
                "evidence_source_ids", []
            ),
            "synthesis_status": result.get(
                "synthesis_status", "unknown"
            ),
            "processing_metadata": {
                **state.get("processing_metadata", {}),
                "stage": "synthesis",
                "c2_agent_output_count": len(agent_outputs),
                "operational_record_count": len(retrieved_records),
            },
        }

    except Exception:
        return {
            "synthesis_status": "error",
            "synthesized_answer": "",
            "error_code": "SYNTHESIS_FAILED",
            "error_message": "Information synthesis failed.",
        }


# =====================================================
# 8. EVIDENCE VALIDATION NODE
# =====================================================

def evidence_validation_node(state: S6State) -> dict[str, Any]:
    """
    Validates citations before the answer is released.

    C2 agent outputs are never added to the evidence
    source collection.
    """

    if state.get("synthesis_status") != "success":
        return {
            "evidence_validation_status": "not_applicable",
            "evidence_validation_errors": [],
        }

    try:
        service = get_evidence_service()

        synthesis = {
            "evidence_source_ids": state.get(
                "evidence_sources", []
            )
        }

        result = service.validate_synthesis(
            synthesis=synthesis,
            evidence_sources=state.get(
                "retrieval_sources", []
            ),
        )

        validation_status = result.get(
            "evidence_validation_status", "failed"
        )

        if (
            state.get("retrieved_records")
            and validation_status != "passed"
        ):
            validation_status = "failed"

        return {
            "evidence_validation_status": validation_status,
            "evidence_validation_errors": result.get(
                "evidence_validation_errors", []
            ),
            "evidence_sources": result.get(
                "validated_citations", []
            ),
        }

    except Exception:
        return {
            "evidence_validation_status": "failed",
            "evidence_validation_errors": [
                "Evidence validation service failed."
            ],
        }


# =====================================================
# 9. FINAL RESPONSE NODE
# =====================================================

def response_node(state: S6State) -> dict[str, Any]:
    """
    Builds the final structured S6 response.
    """

    if state.get("execution_status") == "failed":
        response_status = "failed"
        answer = "The request could not be processed successfully."

    elif state.get("authorization_decision") != "ALLOW":
        response_status = "denied"
        answer = (
            "Your request could not be completed because "
            "authorization was denied."
        )

    elif state.get("synthesis_status") == "error":
        response_status = "failed"
        answer = "An error occurred while generating the response."

    elif state.get("synthesis_status") == "insufficient_data":
        response_status = "insufficient_data"
        answer = state.get("synthesized_answer", "")

    elif state.get("evidence_validation_status") == "failed":
        response_status = "evidence_validation_failed"
        answer = (
            "The response could not be released because "
            "its evidence references failed validation."
        )

    elif state.get("clarification_required"):
        response_status = "clarification_required"
        answer = state.get(
            "clarification_message",
            "Please provide additional information.",
        )

    else:
        response_status = "success"
        answer = state.get("synthesized_answer", "")

    response = {
        "request_id": state.get("request_id", ""),
        "response_type": state.get("query_type", "unknown"),
        "response_status": response_status,
        "answer": answer,
        "key_facts": state.get("key_facts", []),
        "operational_status": state.get(
            "operational_status", "unknown"
        ),
        "identified_risks": state.get(
            "identified_risks", []
        ),
        "recommendations": state.get(
            "recommendations", []
        ),
        "evidence_sources": state.get(
            "evidence_sources", []
        ),
        "limitations": state.get("limitations", []),
        "clarification_required": state.get(
            "clarification_required", False
        ),
        "clarification_message": state.get(
            "clarification_message"
        ),
        "error_code": state.get("error_code"),
        "error_message": state.get("error_message"),
    }

    return {
        "response": response,
        "response_type": response["response_type"],
        "response_status": response_status,
        "final_answer": answer,
        "execution_status": response_status,
    }


# =====================================================
# 10. ERROR NODE
# =====================================================

def error_node(state: S6State) -> dict[str, Any]:
    """
    Produces a structured failure response.
    """

    response = {
        "request_id": state.get("request_id", ""),
        "response_type": state.get("query_type", "unknown"),
        "response_status": "failed",
        "answer": "The request could not be completed.",
        "key_facts": [],
        "operational_status": "unknown",
        "identified_risks": [],
        "recommendations": [],
        "evidence_sources": [],
        "limitations": [],
        "clarification_required": False,
        "clarification_message": None,
        "error_code": state.get(
            "error_code", "S6_EXECUTION_ERROR"
        ),
        "error_message": state.get(
            "error_message", "An unexpected error occurred."
        ),
    }

    return {
        "response": response,
        "response_status": "failed",
        "final_answer": response["answer"],
        "execution_status": "failed",
        "error_code": response["error_code"],
        "error_message": response["error_message"],
    }
