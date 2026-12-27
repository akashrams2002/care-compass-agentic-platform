
import pytest

from app.s6.services.authorization_service import (
    AuthorizationService,
    get_authorization_service,
)


@pytest.fixture
def authorization_service():

    policy_rules = {
        "operator": {
            "allowed_actions": [
                "read_operational_data",
            ],
            "allowed_scope": [
                "devices",
                "hospitals",
            ],
            "protected_fields": [
                "patient_phone",
                "patient_address",
            ],
        },
        "admin": {
            "allowed_actions": [
                "read_operational_data",
                "manage_operational_data",
            ],
            "allowed_scope": ["*"],
            "protected_fields": [],
        },
    }

    return AuthorizationService(
        policy_rules=policy_rules,
        policy_version="test-policy-v1",
    )


# =====================================================
# TEST 1: AUTHORIZED OPERATOR
# =====================================================

def test_authorized_operator(authorization_service):

    result = authorization_service.authorize(
        user_id="USER-101",
        user_role="operator",
        action="read_operational_data",
        requested_scope=["devices"],
    )

    assert result.decision == "ALLOW"
    assert result.allowed is True
    assert "devices" in result.permitted_scope

    print("\nTEST 1 PASSED: Authorized operator.")


# =====================================================
# TEST 2: UNAUTHORIZED ACTION
# =====================================================

def test_unauthorized_action(authorization_service):

    result = authorization_service.authorize(
        user_id="USER-102",
        user_role="operator",
        action="delete_operational_data",
        requested_scope=["devices"],
    )

    assert result.decision == "DENY"
    assert result.allowed is False
    assert result.permitted_scope == []

    print("\nTEST 2 PASSED: Unauthorized action denied.")


# =====================================================
# TEST 3: MISSING USER IDENTITY
# =====================================================

def test_missing_user_identity(authorization_service):

    result = authorization_service.authorize(
        user_id="",
        user_role="operator",
        action="read_operational_data",
        requested_scope=["devices"],
    )

    assert result.decision == "DENY"
    assert result.allowed is False

    print("\nTEST 3 PASSED: Missing identity denied.")


# =====================================================
# TEST 4: UNKNOWN USER ROLE
# =====================================================

def test_unknown_user_role(authorization_service):

    result = authorization_service.authorize(
        user_id="USER-103",
        user_role="unknown_role",
        action="read_operational_data",
        requested_scope=["devices"],
    )

    assert result.decision == "DENY"
    assert result.allowed is False

    print("\nTEST 4 PASSED: Unknown role denied.")


# =====================================================
# TEST 5: RESTRICTED DATA SCOPE
# =====================================================

def test_restricted_data_scope(authorization_service):

    result = authorization_service.authorize(
        user_id="USER-104",
        user_role="operator",
        action="read_operational_data",
        requested_scope=[
            "devices",
            "financial_records",
        ],
    )

    assert result.decision == "ALLOW"

    assert result.permitted_scope == [
        "devices",
    ]

    assert "financial_records" not in result.permitted_scope

    assert "patient_phone" in result.redacted_fields

    assert result.policy_version == "test-policy-v1"

    print("\nTEST 5 PASSED: Restricted scope filtered.")


# =====================================================
# TEST 6: DEFAULT DENY POLICY
# =====================================================

def test_default_authorization_denied():

    service = get_authorization_service()

    result = service.authorize(
        user_id="USER-105",
        user_role="operator",
        action="read_operational_data",
        requested_scope=["devices"],
    )

    assert result.decision == "DENY"
    assert result.allowed is False

    print("\nTEST 6 PASSED: Default policy denies access.")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
