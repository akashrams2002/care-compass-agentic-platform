
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AuthorizationResult:
    decision: str
    permitted_scope: list[str] = field(default_factory=list)
    redacted_fields: list[str] = field(default_factory=list)
    reason: str = ""
    policy_version: str = "mock-policy-v1"

    @property
    def allowed(self) -> bool:
        return self.decision == "ALLOW"

    def to_dict(self) -> dict[str, Any]:
        return {
            "authorization_decision": self.decision,
            "authorization_status": (
                "authorized" if self.allowed else "denied"
            ),
            "permitted_scope": self.permitted_scope,
            "redacted_fields": self.redacted_fields,
            "policy_reason": self.reason,
            "policy_version": self.policy_version,
        }


class AuthorizationService:
    """
    S6 adapter for C3 Policy / Guardrail.

    This is a development mock implementation.

    Production integration must replace the mock policy
    evaluator with the approved C3 service interface.

    Missing permissions always result in DENY.
    """

    def __init__(
        self,
        policy_rules: dict[str, Any] | None = None,
        policy_version: str = "mock-policy-v1",
    ):
        self.policy_rules = policy_rules or {}
        self.policy_version = policy_version

    def authorize(
        self,
        user_id: str,
        user_role: str,
        action: str,
        requested_scope: list[str] | None = None,
    ) -> AuthorizationResult:

        requested_scope = requested_scope or []

        # -------------------------------------------------
        # 1. Validate identity
        # -------------------------------------------------

        if not user_id or not user_id.strip():
            return self._deny("Missing user identity.")

        if not user_role or not user_role.strip():
            return self._deny("Missing user role.")

        if not action or not action.strip():
            return self._deny("Missing requested action.")

        # -------------------------------------------------
        # 2. Find role policy
        # -------------------------------------------------

        role_policy = self.policy_rules.get(user_role)

        if not isinstance(role_policy, dict):
            return self._deny(
                f"No authorization policy found for role: {user_role}"
            )

        # -------------------------------------------------
        # 3. Check permitted actions
        # -------------------------------------------------

        allowed_actions = role_policy.get("allowed_actions", [])

        if action not in allowed_actions:
            return self._deny(
                f"Action '{action}' is not permitted for role '{user_role}'."
            )

        # -------------------------------------------------
        # 4. Check requested data scope
        # -------------------------------------------------

        allowed_scope = role_policy.get("allowed_scope", [])

        if not isinstance(allowed_scope, list):
            return self._deny("Invalid policy scope configuration.")

        if "*" in allowed_scope:
            permitted_scope = list(requested_scope)
        else:
            permitted_scope = [
                item
                for item in requested_scope
                if item in allowed_scope
            ]

        denied_scope = [
            item
            for item in requested_scope
            if item not in permitted_scope
        ]

        # -------------------------------------------------
        # 5. Determine protected fields
        # -------------------------------------------------

        protected_fields = role_policy.get(
            "protected_fields",
            []
        )

        if not isinstance(protected_fields, list):
            return self._deny("Invalid protected-field configuration.")

        redacted_fields = list(protected_fields)

        # -------------------------------------------------
        # 6. Return authorization result
        # -------------------------------------------------

        return AuthorizationResult(
            decision="ALLOW",
            permitted_scope=permitted_scope,
            redacted_fields=redacted_fields,
            reason=(
                "Action authorized by mock policy. "
                f"Restricted scope: {denied_scope}"
            ),
            policy_version=self.policy_version,
        )

    def _deny(self, reason: str) -> AuthorizationResult:
        return AuthorizationResult(
            decision="DENY",
            permitted_scope=[],
            redacted_fields=[],
            reason=reason,
            policy_version=self.policy_version,
        )


# -----------------------------------------------------
# Default S6 authorization service
# -----------------------------------------------------

def get_authorization_service() -> AuthorizationService:
    """
    Returns a deny-by-default authorization service.

    Explicit mock policy rules can be injected during
    testing. No production permissions are assumed.
    """

    return AuthorizationService()


def check_authorization(
    user_id: str,
    user_role: str,
    action: str,
    requested_scope: list[str] | None = None,
) -> dict[str, Any]:

    service = get_authorization_service()

    result = service.authorize(
        user_id=user_id,
        user_role=user_role,
        action=action,
        requested_scope=requested_scope,
    )

    return result.to_dict()
