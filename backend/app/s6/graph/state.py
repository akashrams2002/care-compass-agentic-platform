
from typing import Any, TypedDict


class S6State(TypedDict, total=False):
    """
    Central LangGraph state for the S6 Operations Copilot
    and Briefing Agent.

    Carries operator requests, C1/C2 integration data,
    authorization decisions, retrieved operational data,
    memory context, evidence references and final responses.
    """

    # -------------------------------------------------
    # 1. Incoming operator request
    # -------------------------------------------------

    request_id: str
    user_query: str
    user_id: str
    user_role: str

    request_context: dict[str, Any]
    access_context: dict[str, Any]

    case_id: str
    workflow_id: str

    # -------------------------------------------------
    # 2. C1/C2 integration
    # -------------------------------------------------

    agent_outputs: list[dict[str, Any]]
    integration_metadata: dict[str, Any]

    # -------------------------------------------------
    # 3. Query classification
    # -------------------------------------------------

    query_type: str
    query_intent: str
    query_entities: dict[str, Any]
    classification_confidence: float

    clarification_required: bool
    clarification_message: str

    # -------------------------------------------------
    # 4. C3 - Policy / Guardrail
    # -------------------------------------------------

    authorization_decision: str
    authorization_status: str

    permitted_scope: list[str]
    redacted_fields: list[str]

    policy_reason: str
    policy_version: str

    authorization_error: str

    # -------------------------------------------------
    # 5. C4 - Memory
    # -------------------------------------------------

    memory_context: dict[str, Any]
    memory_references: list[dict[str, Any]]

    memory_retrieval_status: str
    memory_update_status: str

    # -------------------------------------------------
    # 6. Operational information retrieval
    # -------------------------------------------------

    retrieval_query: str

    retrieved_records: list[dict[str, Any]]
    retrieved_documents: list[dict[str, Any]]

    retrieval_sources: list[dict[str, Any]]
    retrieval_status: str

    retrieval_error: str

    # -------------------------------------------------
    # 7. Information synthesis
    # -------------------------------------------------

    synthesized_answer: str

    key_facts: list[str]
    operational_status: str
    identified_risks: list[str]

    recommendations: list[str]
    limitations: list[str]

    synthesis_status: str

    # -------------------------------------------------
    # 8. Evidence and citation validation
    # -------------------------------------------------

    evidence_sources: list[dict[str, Any]]

    evidence_validation_status: str
    evidence_validation_errors: list[str]

    unsupported_claims: list[str]

    # -------------------------------------------------
    # 9. Final response
    # -------------------------------------------------

    response: dict[str, Any]

    response_type: str
    response_status: str

    final_answer: str

    # -------------------------------------------------
    # 10. Execution status and error handling
    # -------------------------------------------------

    execution_status: str

    error_code: str
    error_message: str

    processing_metadata: dict[str, Any]
