"""Care Compass host adapters for the namespaced S6 workflow."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.config import get_settings
from app.routes.sarah_copilot import ROLE_DATASETS, _dataset_rows
from app.s6.agents.query_classifier import QueryClassifier
from app.s6.services.authorization_service import AuthorizationResult
from app.s6.services.retrieval_service import RetrievalService
from app.s6.services.synthesis_service import SynthesisService


class CareCompassAuthorizationService:
    """Strict role/dataset authorization using Care Compass's existing ACL."""

    def authorize(
        self,
        user_id: str,
        user_role: str,
        action: str,
        requested_scope: list[str] | None = None,
    ) -> AuthorizationResult:
        scope = requested_scope or []
        if not user_id or not user_role or action != "read_operational_data":
            return AuthorizationResult("DENY", reason="Identity or action is not authorized.", policy_version="care-compass-role-datasets")
        if not isinstance(scope, list) or not scope or any(not isinstance(x, str) or not x for x in scope):
            return AuthorizationResult("DENY", reason="A valid dataset scope is required.", policy_version="care-compass-role-datasets")
        allowed = ROLE_DATASETS.get(user_role)
        if not allowed or any(dataset not in allowed for dataset in scope):
            return AuthorizationResult("DENY", reason="One or more requested datasets are not authorized.", policy_version="care-compass-role-datasets")
        return AuthorizationResult("ALLOW", permitted_scope=list(dict.fromkeys(scope)), reason="Authorized by the Care Compass role dataset allowlist.", policy_version="care-compass-role-datasets")


class CareCompassOperationalDataProvider:
    """Read through the existing role-scoped PostgreSQL dataset helper."""

    _record_id_fields = {
        "nursing_workforce": "nurse_id",
        "patient_alerts": "risk_id",
        "patients": "patient_id",
        "my_care": "patient_id",
        "facilities": "hospital_id",
        "therapy": "session_id",
        "devices": "device_id",
        "device_alarms": "alarm_id",
        "maintenance": "record_id",
        "logistics": "shipment_id",
        "shipment_events": "shipment_event_id",
        "distribution_centers": "distribution_center_id",
        "suppliers": "supplier_id",
        "inventory": "inventory_id",
        "resilience": "alert_id",
    }

    def search(
        self,
        query: str,
        query_entities: dict[str, Any],
        permitted_scope: list[str],
        actor_context: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if not isinstance(actor_context, dict):
            raise PermissionError("Authenticated actor context is required.")
        actor = actor_context.get("actor")
        if not isinstance(actor, dict) or actor.get("role") not in ROLE_DATASETS:
            raise PermissionError("Authenticated actor context is invalid.")
        role = actor.get("role")
        if role == "Nurse" and not actor.get("nurseId"):
            raise PermissionError("The authenticated nurse identity is unavailable.")
        allowed = ROLE_DATASETS[role]
        if not permitted_scope or any(dataset not in allowed for dataset in permitted_scope):
            raise PermissionError("Retrieval scope is not authorized.")

        records: list[dict[str, Any]] = []
        for dataset in permitted_scope:
            rows = _dataset_rows(dataset, query, actor)
            id_field = self._record_id_fields.get(dataset)
            if not id_field:
                raise ValueError(f"No trusted record identifier is configured for {dataset}.")
            for row in rows:
                record_id = row.get(id_field)
                if record_id is None or str(record_id).strip() == "":
                    continue
                stable_id = str(record_id)
                records.append({
                    **row,
                    "domain": dataset,
                    "source_id": f"care-compass:{dataset}:{stable_id}",
                    "source_type": "care_compass_postgresql_record",
                    "source_name": f"Care Compass PostgreSQL dataset: {dataset}",
                    "record_id": stable_id,
                    "description": f"Returned record {stable_id} from dataset {dataset}.",
                    "reference": f"{dataset}/{stable_id}",
                    "provenance": {"provider": "Care Compass PostgreSQL", "dataset": dataset, "record_id": stable_id},
                })
        return records


def get_authorization_service() -> CareCompassAuthorizationService:
    return _authorization_service


_authorization_service = CareCompassAuthorizationService()


@lru_cache(maxsize=1)
def get_retrieval_service() -> RetrievalService:
    return RetrievalService(provider=CareCompassOperationalDataProvider())


def _gemini_client():
    settings = get_settings()
    if not settings.gemini_enabled_for_local:
        raise RuntimeError("Gemini is not enabled for the configured Care Compass environment.")
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=settings.gemini_model.strip(),
        google_api_key=settings.gemini_api_key,
    )


def get_query_classifier() -> QueryClassifier:
    return QueryClassifier(llm=_gemini_client())


@lru_cache(maxsize=1)
def get_synthesis_service() -> SynthesisService:
    return SynthesisService(llm=_gemini_client())
