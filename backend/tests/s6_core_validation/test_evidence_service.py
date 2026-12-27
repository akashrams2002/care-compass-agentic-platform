
import pytest

from app.s6.services.evidence_service import EvidenceService


@pytest.fixture
def evidence_service():
    return EvidenceService()


@pytest.fixture
def evidence_sources():

    return [
        {
            "source_id": "SRC-001",
            "source_type": "database",
            "source_name": "Device Database",
            "record_id": "DEV-101",
            "description": "Device operational record",
            "reference": "device/DEV-101",
            "retrieved_at": "2026-12-13T08:00:00+00:00",
        },
        {
            "source_id": "SRC-002",
            "source_type": "database",
            "source_name": "Hospital Database",
            "record_id": "H-101",
            "description": "Hospital operational record",
            "reference": "hospital/H-101",
            "retrieved_at": "2026-12-13T08:00:00+00:00",
        },
    ]


# =====================================================
# TEST 1: VALID CITATION
# =====================================================

def test_valid_citation(
    evidence_service,
    evidence_sources,
):

    result = evidence_service.validate_citations(
        cited_source_ids=["SRC-001"],
        evidence_sources=evidence_sources,
    )

    assert result["status"] == "valid"

    assert len(result["validated_citations"]) == 1

    assert (
        result["validated_citations"][0]["source_id"]
        == "SRC-001"
    )

    print("\nTEST 1 PASSED: Valid citation resolved.")


# =====================================================
# TEST 2: INVALID CITATION
# =====================================================

def test_invalid_citation(
    evidence_service,
    evidence_sources,
):

    result = evidence_service.validate_citations(
        cited_source_ids=["FAKE-SRC-999"],
        evidence_sources=evidence_sources,
    )

    assert result["status"] == "invalid"

    assert result["invalid_source_ids"] == [
        "FAKE-SRC-999"
    ]

    assert result["validated_citations"] == []

    print("\nTEST 2 PASSED: Invalid citation rejected.")


# =====================================================
# TEST 3: DUPLICATE CITATIONS
# =====================================================

def test_duplicate_citations(
    evidence_service,
    evidence_sources,
):

    result = evidence_service.validate_citations(
        cited_source_ids=[
            "SRC-001",
            "SRC-001",
            "SRC-002",
        ],
        evidence_sources=evidence_sources,
    )

    assert result["status"] == "valid"

    assert len(result["validated_citations"]) == 2

    source_ids = [
        item["source_id"]
        for item in result["validated_citations"]
    ]

    assert source_ids == [
        "SRC-001",
        "SRC-002",
    ]

    print("\nTEST 3 PASSED: Duplicate citations handled.")


# =====================================================
# TEST 4: DUPLICATE SOURCE IDS
# =====================================================

def test_duplicate_source_ids(
    evidence_service,
    evidence_sources,
):

    duplicate_sources = evidence_sources + [
        {
            "source_id": "SRC-001",
            "source_type": "database",
            "record_id": "DEV-999",
        }
    ]

    result = evidence_service.validate_citations(
        cited_source_ids=["SRC-001"],
        evidence_sources=duplicate_sources,
    )

    assert result["status"] == "invalid"

    assert any(
        "Duplicate evidence source ID" in error
        for error in result["validation_errors"]
    )

    print("\nTEST 4 PASSED: Duplicate source IDs detected.")


# =====================================================
# TEST 5: MISSING SOURCE ID
# =====================================================

def test_missing_source_id(evidence_service):

    malformed_sources = [
        {
            "source_type": "database",
            "record_id": "DEV-101",
        }
    ]

    result = evidence_service.validate_citations(
        cited_source_ids=["SRC-001"],
        evidence_sources=malformed_sources,
    )

    assert result["status"] == "invalid"

    assert any(
        "missing a valid source ID" in error
        for error in result["validation_errors"]
    )

    print("\nTEST 5 PASSED: Missing source ID detected.")


# =====================================================
# TEST 6: SYNTHESIS EVIDENCE VALIDATION
# =====================================================

def test_synthesis_evidence_validation(
    evidence_service,
    evidence_sources,
):

    synthesis = {
        "evidence_source_ids": [
            "SRC-001",
            "SRC-002",
        ]
    }

    result = evidence_service.validate_synthesis(
        synthesis=synthesis,
        evidence_sources=evidence_sources,
    )

    assert result["status"] == "valid"

    assert result["evidence_validation_status"] == "passed"

    assert len(result["validated_citations"]) == 2

    assert result["evidence_validation_errors"] == []

    print("\nTEST 6 PASSED: Synthesis evidence validated.")


# =====================================================
# TEST 7: EMPTY CITATIONS
# =====================================================

def test_empty_citations(
    evidence_service,
    evidence_sources,
):

    result = evidence_service.validate_citations(
        cited_source_ids=[],
        evidence_sources=evidence_sources,
    )

    assert result["status"] == "no_citations"

    assert result["validated_citations"] == []

    assert result["invalid_source_ids"] == []

    print("\nTEST 7 PASSED: Empty citations handled.")


# =====================================================
# TEST EXECUTION
# =====================================================

if __name__ == "__main__":

    pytest.main([
        __file__,
        "-v",
        "-s",
    ])