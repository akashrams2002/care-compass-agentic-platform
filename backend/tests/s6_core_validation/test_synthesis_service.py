
import json
import os
from types import SimpleNamespace

import pytest

from app.s6.services.synthesis_service import (
    SynthesisService,
    get_synthesis_service,
)


# =====================================================
# MOCK GEMINI RESPONSE
# =====================================================

class MockGemini:

    def __init__(self, response_content):
        self.response_content = response_content
        self.call_count = 0

    def invoke(self, prompt):

        self.call_count += 1

        return SimpleNamespace(
            content=self.response_content
        )


# =====================================================
# TEST DATA
# =====================================================

SAMPLE_RECORDS = [
    {
        "source_id": "SRC-001",
        "source_type": "database",
        "record_id": "DEV-101",
        "device_id": "DEV-101",
        "device_status": "active",
        "description": "Hospital monitoring device",
    }
]

SAMPLE_SOURCES = [
    {
        "source_id": "SRC-001",
        "source_type": "database",
        "source_name": "Device Database",
        "record_id": "DEV-101",
        "description": "Hospital monitoring device",
        "reference": "device/DEV-101",
        "retrieved_at": "2026-12-13T08:00:00+00:00",
    }
]

SAMPLE_SYNTHESIS = {
    "title": "Device Operational Summary",
    "summary": "Device DEV-101 is currently active.",
    "key_facts": [
        "Device DEV-101 has active status."
    ],
    "operational_status": "active",
    "identified_risks": [],
    "recommendations": [
        "Continue routine monitoring."
    ],
    "evidence_source_ids": ["SRC-001"],
    "limitations": [],
}


# =====================================================
# FIXTURE: CREATE SYNTHESIS SERVICE
# =====================================================

@pytest.fixture
def synthesis_service():

    service = object.__new__(SynthesisService)

    service.llm = MockGemini(
        json.dumps(SAMPLE_SYNTHESIS)
    )

    return service


# =====================================================
# TEST 1: SUCCESSFUL SYNTHESIS
# =====================================================

def test_successful_synthesis(synthesis_service):

    result = synthesis_service.synthesize(
        user_query="What is the status of device DEV-101?",
        query_type="operational_question",
        retrieved_records=SAMPLE_RECORDS,
        evidence_sources=SAMPLE_SOURCES,
    )

    assert result["synthesis_status"] == "success"

    assert result["title"] == "Device Operational Summary"

    assert result["operational_status"] == "active"

    assert len(result["key_facts"]) == 1

    assert result["evidence_source_ids"] == ["SRC-001"]

    assert synthesis_service.llm.call_count == 1

    print("\nTEST 1 PASSED: Operational synthesis successful.")


# =====================================================
# TEST 2: INSUFFICIENT DATA
# =====================================================

def test_insufficient_data(synthesis_service):

    result = synthesis_service.synthesize(
        user_query="What is the status of device DEV-999?",
        query_type="operational_question",
        retrieved_records=[],
        evidence_sources=[],
    )

    assert result["synthesis_status"] == "insufficient_data"

    assert result["operational_status"] == "unknown"

    assert result["key_facts"] == []

    assert result["evidence_source_ids"] == []

    # Gemini must not be called when no records exist.
    assert synthesis_service.llm.call_count == 0

    print("\nTEST 2 PASSED: Insufficient data handled correctly.")


# =====================================================
# TEST 3: INVALID GEMINI JSON
# =====================================================

def test_invalid_gemini_json(synthesis_service):

    invalid_response = SimpleNamespace(
        content="This is not valid JSON."
    )

    with pytest.raises(
        ValueError,
        match="invalid synthesis JSON",
    ):

        synthesis_service._parse_response(
            response=invalid_response,
            evidence_sources=SAMPLE_SOURCES,
        )

    print("\nTEST 3 PASSED: Invalid Gemini JSON rejected.")


# =====================================================
# TEST 4: FABRICATED CITATION
# =====================================================

def test_fabricated_citation_rejected(synthesis_service):

    fabricated_synthesis = dict(SAMPLE_SYNTHESIS)

    fabricated_synthesis["evidence_source_ids"] = [
        "FAKE-SOURCE-999"
    ]

    response = SimpleNamespace(
        content=json.dumps(fabricated_synthesis)
    )

    with pytest.raises(
        ValueError,
        match="unavailable evidence sources",
    ):

        synthesis_service._parse_response(
            response=response,
            evidence_sources=SAMPLE_SOURCES,
        )

    print("\nTEST 4 PASSED: Fabricated citation rejected.")


# =====================================================
# TEST 5: VALID EVIDENCE REFERENCE
# =====================================================

def test_valid_evidence_reference(synthesis_service):

    response = SimpleNamespace(
        content=json.dumps(SAMPLE_SYNTHESIS)
    )

    result = synthesis_service._parse_response(
        response=response,
        evidence_sources=SAMPLE_SOURCES,
    )

    available_ids = {
        source["source_id"]
        for source in SAMPLE_SOURCES
    }

    assert result["synthesis_status"] == "success"

    assert all(
        source_id in available_ids
        for source_id in result["evidence_source_ids"]
    )

    print("\nTEST 5 PASSED: Evidence references validated.")


# =====================================================
# OPTIONAL LIVE GEMINI INTEGRATION TEST
# =====================================================

@pytest.mark.skipif(
    os.getenv("RUN_GEMINI_INTEGRATION") != "1",
    reason="Live Gemini integration test is disabled.",
)
def test_live_gemini_integration():

    service = get_synthesis_service()

    result = service.synthesize(
        user_query="What is the operational status of DEV-101?",
        query_type="operational_question",
        retrieved_records=SAMPLE_RECORDS,
        evidence_sources=SAMPLE_SOURCES,
    )

    assert result["synthesis_status"] == "success"

    assert result["summary"]

    print("\nLIVE GEMINI INTEGRATION TEST PASSED.")

    print("Gemini summary:", result["summary"])


# =====================================================
# TEST EXECUTION
# =====================================================

if __name__ == "__main__":

    pytest.main([
        __file__,
        "-v",
        "-s",
    ])