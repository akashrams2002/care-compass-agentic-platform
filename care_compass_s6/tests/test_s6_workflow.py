
import pytest
from types import SimpleNamespace

from app.graph import nodes
from app.graph.workflow import get_s6_graph

from app.services.authorization_service import AuthorizationService
from app.services.memory_service import MemoryService
from app.services.retrieval_service import (
    MockOperationalDataProvider,
    RetrievalService,
)
from app.services.evidence_service import EvidenceService


# =====================================================
# 1. MOCK QUERY CLASSIFIER
# =====================================================

class MockQueryClassifier:

    def classify(self, query):

        normalized = query.lower()

        if "briefing" in normalized:
            query_type = "operational_briefing"
            entities = {"hospital_id": "H-101"}

        elif "case" in normalized:
            query_type = "case_summary"
            entities = {"case_id": "CASE-101"}

        elif "dev-404" in normalized:
            query_type = "operational_question"
            entities = {"device_id": "DEV-404"}

        else:
            query_type = "operational_question"
            entities = {"device_id": "DEV-101"}

        return SimpleNamespace(
            query_type=SimpleNamespace(value=query_type),
            query_intent=query,
            query_entities=entities,
            confidence=1.0,
            clarification_required=False,
            clarification_message=None,
        )


# =====================================================
# 2. MOCK GEMINI SYNTHESIS SERVICE
# =====================================================

class MockSynthesisService:

    def __init__(self):
        self.last_records = []
        self.last_memory = {}

    def synthesize(
        self,
        user_query,
        query_type,
        retrieved_records,
        evidence_sources,
        memory_context=None,
    ):

        self.last_records = retrieved_records
        self.last_memory = memory_context or {}

        return {
            "title": "Care Compass Operational Briefing",
            "summary": (
                f"Successfully processed request: {user_query}"
            ),
            "key_facts": [
                "Operational records were retrieved."
            ],
            "operational_status": "active",
            "identified_risks": [],
            "recommendations": [
                "Continue routine monitoring."
            ],
            "evidence_source_ids": [
                source["source_id"]
                for source in evidence_sources
            ],
            "limitations": [],
            "synthesis_status": "success",
        }


# =====================================================
# 3. TEST FIXTURE
# =====================================================

@pytest.fixture
def configured_s6_graph(monkeypatch):

    # -----------------------------------------------
    # C3 AUTHORIZATION POLICY
    # -----------------------------------------------

    authorization_service = AuthorizationService(
        policy_rules={
            "operator": {
                "allowed_actions": [
                    "read_operational_data",
                    "read_case_memory",
                ],
                "allowed_scope": [
                    "devices",
                    "hospitals",
                    "cases",
                    "case_memory",
                ],
                "protected_fields": [
                    "patient_phone",
                    "patient_address",
                ],
            }
        },
        policy_version="S6-TEST-POLICY-V1",
    )

    monkeypatch.setattr(
        nodes,
        "get_authorization_service",
        lambda: authorization_service,
    )

    # -----------------------------------------------
    # OPERATIONAL TEST RECORDS
    # -----------------------------------------------

    records = [
        {
            "source_id": "SRC-DEV-101",
            "source_type": "database",
            "source_name": "Device Database",
            "record_id": "DEV-101",
            "domain": "devices",
            "device_id": "DEV-101",
            "device_status": "active",
            "description": "Monitoring device operational record",
            "patient_phone": "9999999999",
        },
        {
            "source_id": "SRC-H-101",
            "source_type": "database",
            "source_name": "Hospital Database",
            "record_id": "H-101",
            "domain": "hospitals",
            "hospital_id": "H-101",
            "hospital_name": "City General Hospital",
            "description": "Hospital operational record",
        },
        {
            "source_id": "SRC-CASE-101",
            "source_type": "database",
            "source_name": "Case Database",
            "record_id": "CASE-101",
            "domain": "cases",
            "case_id": "CASE-101",
            "case_status": "in_progress",
            "description": "Operational case record",
        },
    ]

    provider = MockOperationalDataProvider(
        records=records
    )

    retrieval_service = RetrievalService(
        provider=provider
    )

    monkeypatch.setattr(
        nodes,
        "get_retrieval_service",
        lambda: retrieval_service,
    )

    # -----------------------------------------------
    # C4 MEMORY SERVICE
    # -----------------------------------------------

    memory_service = MemoryService()

    memory_service.store_memory(
        case_id="CASE-101",
        workflow_id="WF-101",
        state_data={
            "previous_outcome": "Technician assigned",
            "case_progress": "Initial inspection completed",
            "last_status": "in_progress",
        },
        authorized=True,
    )

    monkeypatch.setattr(
        nodes,
        "get_memory_service",
        lambda: memory_service,
    )

    # -----------------------------------------------
    # GEMINI SYNTHESIS MOCK
    # -----------------------------------------------

    synthesis_service = MockSynthesisService()

    monkeypatch.setattr(
        nodes,
        "get_synthesis_service",
        lambda: synthesis_service,
    )

    # -----------------------------------------------
    # EVIDENCE VALIDATION
    # -----------------------------------------------

    evidence_service = EvidenceService()

    monkeypatch.setattr(
        nodes,
        "get_evidence_service",
        lambda: evidence_service,
    )

    # -----------------------------------------------
    # QUERY CLASSIFIER MOCK
    # -----------------------------------------------

    monkeypatch.setattr(
        nodes,
        "QueryClassifier",
        MockQueryClassifier,
    )

    return {
        "graph": get_s6_graph(),
        "authorization": authorization_service,
        "memory": memory_service,
        "synthesis": synthesis_service,
    }


# =====================================================
# 4. COMMON REQUEST BUILDER
# =====================================================

def build_request(
    query,
    requested_scope,
    case_id=None,
    workflow_id=None,
    user_role="operator",
):

    return {
        "request_id": "S6-TEST-001",
        "user_query": query,
        "user_id": "USER-101",
        "user_role": user_role,
        "case_id": case_id,
        "workflow_id": workflow_id,
        "request_context": {
            "requested_scope": requested_scope,
        },
        "access_context": {},
    }


# =====================================================
# SCN1: AUTHORIZED OPERATIONAL QUESTION
# =====================================================

def test_scn1_authorized_operational_question(
    configured_s6_graph,
):

    graph = configured_s6_graph["graph"]

    request = build_request(
        query="What is the operational status of device DEV-101?",
        requested_scope=["devices"],
    )

    result = graph.invoke(request)

    response = result["response"]

    assert result["authorization_decision"] == "ALLOW"

    assert result["retrieval_status"] == "success"

    assert response["response_status"] == "success"

    assert response["response_type"] == "operational_question"

    assert len(response["evidence_sources"]) == 1

    # Verify protected fields are redacted before synthesis.
    records = configured_s6_graph["synthesis"].last_records

    assert records[0]["patient_phone"] == "[REDACTED]"

    print("\nSCN1 PASSED: Authorized operational question.")


# =====================================================
# SCN2: OPERATIONAL BRIEFING
# =====================================================

def test_scn2_operational_briefing(
    configured_s6_graph,
):

    graph = configured_s6_graph["graph"]

    request = build_request(
        query="Prepare an operational briefing for hospital H-101.",
        requested_scope=["hospitals"],
    )

    result = graph.invoke(request)

    response = result["response"]

    assert result["authorization_decision"] == "ALLOW"

    assert result["retrieval_status"] == "success"

    assert response["response_status"] == "success"

    assert response["response_type"] == "operational_briefing"

    assert response["answer"]

    assert len(response["evidence_sources"]) == 1

    print("\nSCN2 PASSED: Operational briefing.")


# =====================================================
# SCN3: CASE SUMMARY USING C4 MEMORY
# =====================================================

def test_scn3_case_summary_with_memory(
    configured_s6_graph,
):

    graph = configured_s6_graph["graph"]

    request = build_request(
        query="Summarize case CASE-101.",
        requested_scope=["cases"],
        case_id="CASE-101",
        workflow_id="WF-101",
    )

    result = graph.invoke(request)

    response = result["response"]

    assert result["authorization_decision"] == "ALLOW"

    assert result["memory_retrieval_status"] == "success"

    assert result["memory_context"]["previous_outcome"] == (
        "Technician assigned"
    )

    assert result["retrieval_status"] == "success"

    assert response["response_status"] == "success"

    assert response["response_type"] == "case_summary"

    assert (
        configured_s6_graph["synthesis"].last_memory[
            "previous_outcome"
        ]
        == "Technician assigned"
    )

    print("\nSCN3 PASSED: Case summary with C4 memory.")


# =====================================================
# SCN4: UNAUTHORIZED REQUEST
# =====================================================

def test_scn4_unauthorized_request(
    configured_s6_graph,
):

    graph = configured_s6_graph["graph"]

    request = build_request(
        query="What is the operational status of device DEV-101?",
        requested_scope=["devices"],
        user_role="unauthorized_role",
    )

    result = graph.invoke(request)

    response = result["response"]

    assert result["authorization_decision"] == "DENY"

    assert response["response_status"] == "denied"

    assert result.get("retrieved_records", []) == []

    assert (
        configured_s6_graph["synthesis"].last_records == []
    )

    print("\nSCN4 PASSED: Unauthorized request blocked.")


# =====================================================
# SCN5: INSUFFICIENT INFORMATION
# =====================================================

def test_scn5_insufficient_information(
    configured_s6_graph,
):

    graph = configured_s6_graph["graph"]

    request = build_request(
        query="What is the operational status of device DEV-404?",
        requested_scope=["devices"],
    )

    result = graph.invoke(request)

    response = result["response"]

    assert result["authorization_decision"] == "ALLOW"

    assert result["retrieval_status"] == "not_found"

    assert result["synthesis_status"] == "insufficient_data"

    assert response["response_status"] == "insufficient_data"

    assert response["operational_status"] == "unknown"

    assert response["evidence_sources"] == []

    print("\nSCN5 PASSED: Insufficient information handled safely.")


# =====================================================
# TEST EXECUTION
# =====================================================

if __name__ == "__main__":

    pytest.main([
        __file__,
        "-v",
        "-s",
    ])
