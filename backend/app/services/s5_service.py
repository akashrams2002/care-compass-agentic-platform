"""Authenticated request preparation and invocation for the S5 agent."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.s5.main import S5Application
from app.s5.models.input_schema import ExplanationRequest
from app.services.s5_evidence_verifier import CareCompassS5EvidenceVerifier


class S5Service:
    """Thin host wrapper around S5's existing application interface."""

    def __init__(self, application: S5Application | None = None, evidence_verifier=None):
        self.application = application or S5Application()
        self.evidence_verifier = evidence_verifier or CareCompassS5EvidenceVerifier()

    @staticmethod
    def _validated_request(payload: Any, actor: dict[str, Any], evidence_verifier=None) -> ExplanationRequest:
        if not isinstance(payload, dict):
            raise ValueError("Explanation request must be a JSON object.")

        role = actor.get("role")
        user_id = actor.get("email") or actor.get("employeeId") or actor.get("nurseId")
        if not isinstance(role, str) or not role.strip() or not isinstance(user_id, str) or not user_id.strip():
            raise PermissionError("Authenticated principal is missing an identity or role.")
        evidence_verifier = evidence_verifier or CareCompassS5EvidenceVerifier()

        request_data = deepcopy(payload)
        user_context = request_data.get("user_context")
        if not isinstance(user_context, dict):
            raise ValueError("user_context must be a JSON object.")
        # The authenticated backend principal is authoritative for role.
        user_context["user_role"] = role

        caller = request_data.get("caller")
        if caller is None:
            caller = {"component_id": "care_compass_backend"}
        if isinstance(caller, dict):
            authorization_context = caller.get("authorization_context", {})
            if not isinstance(authorization_context, dict):
                raise ValueError("caller.authorization_context must be a JSON object.")
            authorization_context = deepcopy(authorization_context)
            authorization_context.update({
                "authenticated_user_id": user_id,
                "authenticated_user_role": role,
            })
            caller["authorization_context"] = authorization_context
            request_data["caller"] = caller

        request = ExplanationRequest.model_validate(request_data)
        for evidence in request.evidence:
            if evidence.metadata.get("mock_execution") is True:
                raise ValueError("Mock evidence cannot be used as source evidence.")
            provenance = evidence.metadata.get("provenance")
            if isinstance(provenance, dict) and provenance.get("mock_execution") is True:
                raise ValueError("Mock evidence cannot be used as source evidence.")
            evidence_verifier.verify(evidence, actor)
        return request

    def process_request(self, payload: Any, actor: dict[str, Any]) -> dict[str, Any]:
        """Validate host identity, then delegate unchanged source data to S5."""
        request = self._validated_request(payload, actor, self.evidence_verifier)
        result = self.application.process_request(request.model_dump(mode="json"))
        if not isinstance(result, dict):
            raise RuntimeError("S5 returned an invalid application result.")
        return {
            "request": request,
            "result": result,
        }
