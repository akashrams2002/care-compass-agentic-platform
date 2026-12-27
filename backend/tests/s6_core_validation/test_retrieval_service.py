
import pytest

from app.s6.services.retrieval_service import (
    MockOperationalDataProvider,
    RetrievalService,
)


@pytest.fixture
def retrieval_service():

    mock_records = [
        {
            "source_id": "SRC-001",
            "source_type": "database",
            "source_name": "Device Database",
            "record_id": "DEV-101",
            "domain": "devices",
            "device_id": "DEV-101",
            "device_status": "active",
            "description": "Hospital monitoring device",
        },
        {
            "source_id": "SRC-002",
            "source_type": "database",
            "source_name": "Hospital Database",
            "record_id": "H-101",
            "domain": "hospitals",
            "hospital_id": "H-101",
            "hospital_name": "City General Hospital",
            "description": "Hospital operational record",
        },
        {
            "source_id": "SRC-003",
            "source_type": "database",
            "source_name": "Service Events Database",
            "record_id": "SE-101",
            "domain": "service_events",
            "event_id": "SE-101",
            "event_status": "open",
            "description": "Device maintenance event",
        },
    ]

    provider = MockOperationalDataProvider(
        records=mock_records
    )

    return RetrievalService(provider=provider)


# =====================================================
# TEST 1: RETRIEVE DEVICE RECORD
# =====================================================

def test_retrieve_device_record(retrieval_service):

    result = retrieval_service.retrieve(
        query="DEV-101",
        query_entities={
            "device_id": "DEV-101",
        },
        permitted_scope=["devices"],
        authorization_decision="ALLOW",
    )

    assert result["status"] == "success"
    assert result["retrieved_count"] == 1

    assert (
        result["retrieved_records"][0]["device_id"]
        == "DEV-101"
    )

    assert result["retrieval_sources"][0]["source_id"] == "SRC-001"

    print("\nTEST 1 PASSED: Device record retrieved.")


# =====================================================
# TEST 2: RETRIEVE HOSPITAL RECORD
# =====================================================

def test_retrieve_hospital_record(retrieval_service):

    result = retrieval_service.retrieve(
        query="H-101",
        query_entities={
            "hospital_id": "H-101",
        },
        permitted_scope=["hospitals"],
        authorization_decision="ALLOW",
    )

    assert result["status"] == "success"

    assert (
        result["retrieved_records"][0]["hospital_name"]
        == "City General Hospital"
    )

    print("\nTEST 2 PASSED: Hospital record retrieved.")


# =====================================================
# TEST 3: UNAUTHORIZED RETRIEVAL
# =====================================================

def test_unauthorized_retrieval(retrieval_service):

    result = retrieval_service.retrieve(
        query="DEV-101",
        query_entities={
            "device_id": "DEV-101",
        },
        permitted_scope=["devices"],
        authorization_decision="DENY",
    )

    assert result["status"] == "denied"
    assert result["retrieved_records"] == []
    assert result["retrieval_sources"] == []

    print("\nTEST 3 PASSED: Unauthorized retrieval blocked.")


# =====================================================
# TEST 4: RESTRICTED DATA SCOPE
# =====================================================

def test_restricted_data_scope(retrieval_service):

    result = retrieval_service.retrieve(
        query="DEV-101",
        query_entities={
            "device_id": "DEV-101",
        },
        permitted_scope=["hospitals"],
        authorization_decision="ALLOW",
    )

    assert result["status"] == "not_found"
    assert result["retrieved_records"] == []

    print("\nTEST 4 PASSED: Restricted scope enforced.")


# =====================================================
# TEST 5: RECORD NOT FOUND
# =====================================================

def test_record_not_found(retrieval_service):

    result = retrieval_service.retrieve(
        query="DEV-999",
        query_entities={
            "device_id": "DEV-999",
        },
        permitted_scope=["devices"],
        authorization_decision="ALLOW",
    )

    assert result["status"] == "not_found"
    assert result["retrieved_count"] == 0

    print("\nTEST 5 PASSED: Missing record handled correctly.")


# =====================================================
# TEST 6: EMPTY QUERY
# =====================================================

def test_empty_query(retrieval_service):

    result = retrieval_service.retrieve(
        query="",
        query_entities={},
        permitted_scope=["devices"],
        authorization_decision="ALLOW",
    )

    assert result["status"] == "error"
    assert result["retrieved_records"] == []

    print("\nTEST 6 PASSED: Empty query rejected.")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
