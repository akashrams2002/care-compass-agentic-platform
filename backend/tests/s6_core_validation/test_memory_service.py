
import pytest

from app.s6.services.memory_service import MemoryService


@pytest.fixture
def memory_service():
    return MemoryService()


# =====================================================
# TEST 1: STORE MEMORY
# =====================================================

def test_store_memory(memory_service):

    result = memory_service.store_memory(
        case_id="CASE-101",
        workflow_id="WF-101",
        state_data={
            "case_status": "open",
            "priority": "high",
            "previous_outcome": "Technician assigned",
        },
        authorized=True,
    )

    assert result["status"] == "success"
    assert result["case_id"] == "CASE-101"
    assert result["workflow_id"] == "WF-101"
    assert result["version"] == 1
    assert result["record_id"]

    print("\nTEST 1 PASSED: Memory stored successfully.")


# =====================================================
# TEST 2: RETRIEVE MEMORY
# =====================================================

def test_retrieve_memory(memory_service):

    memory_service.store_memory(
        case_id="CASE-102",
        workflow_id="WF-102",
        state_data={
            "case_status": "in_progress",
            "priority": "medium",
        },
        authorized=True,
    )

    result = memory_service.retrieve_memory(
        case_id="CASE-102",
        workflow_id="WF-102",
        authorized=True,
    )

    assert result["status"] == "success"

    assert result["memory_context"]["case_status"] == "in_progress"

    assert result["memory_context"]["priority"] == "medium"

    assert len(result["memory_references"]) == 1

    print("\nTEST 2 PASSED: Memory retrieved successfully.")


# =====================================================
# TEST 3: UNAUTHORIZED STORAGE
# =====================================================

def test_unauthorized_storage(memory_service):

    with pytest.raises(PermissionError):

        memory_service.store_memory(
            case_id="CASE-103",
            workflow_id="WF-103",
            state_data={"status": "open"},
            authorized=False,
        )

    print("\nTEST 3 PASSED: Unauthorized storage blocked.")


# =====================================================
# TEST 4: UNAUTHORIZED RETRIEVAL
# =====================================================

def test_unauthorized_retrieval(memory_service):

    memory_service.store_memory(
        case_id="CASE-104",
        workflow_id="WF-104",
        state_data={"status": "open"},
        authorized=True,
    )

    with pytest.raises(PermissionError):

        memory_service.retrieve_memory(
            case_id="CASE-104",
            workflow_id="WF-104",
            authorized=False,
        )

    print("\nTEST 4 PASSED: Unauthorized retrieval blocked.")


# =====================================================
# TEST 5: CROSS-CASE DATA ISOLATION
# =====================================================

def test_cross_case_isolation(memory_service):

    memory_service.store_memory(
        case_id="CASE-105",
        workflow_id="WF-105",
        state_data={
            "case_status": "confidential_case_A",
        },
        authorized=True,
    )

    result = memory_service.retrieve_memory(
        case_id="CASE-999",
        workflow_id="WF-105",
        authorized=True,
    )

    assert result["status"] == "not_found"
    assert result["memory_context"] == {}
    assert result["memory_references"] == []

    print("\nTEST 5 PASSED: Cross-case data leakage prevented.")


# =====================================================
# TEST 6: MEMORY VERSION HISTORY
# =====================================================

def test_memory_version_history(memory_service):

    first = memory_service.store_memory(
        case_id="CASE-106",
        workflow_id="WF-106",
        state_data={"case_status": "open"},
        authorized=True,
    )

    second = memory_service.store_memory(
        case_id="CASE-106",
        workflow_id="WF-106",
        state_data={"case_status": "resolved"},
        authorized=True,
    )

    assert first["version"] == 1
    assert second["version"] == 2

    result = memory_service.retrieve_memory(
        case_id="CASE-106",
        workflow_id="WF-106",
        authorized=True,
    )

    assert result["memory_context"]["case_status"] == "resolved"

    history = memory_service.get_memory_history(
        case_id="CASE-106",
        workflow_id="WF-106",
        authorized=True,
    )

    assert len(history) == 2
    assert history[0]["version"] == 1
    assert history[1]["version"] == 2

    print("\nTEST 6 PASSED: Memory version history maintained.")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
