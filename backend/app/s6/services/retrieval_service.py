
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Protocol


class OperationalDataProvider(Protocol):
    """
    Contract for approved operational data providers.

    Future implementations can connect to PostgreSQL,
    FastAPI endpoints or approved external APIs.
    """

    def search(
        self,
        query: str,
        query_entities: dict[str, Any],
        permitted_scope: list[str],
        actor_context: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        ...


class MockOperationalDataProvider:
    """
    Development-only operational data provider.

    Records must be explicitly supplied during initialization.
    No real Care Compass records are assumed.
    """

    def __init__(
        self,
        records: list[dict[str, Any]] | None = None,
    ):
        self.records = deepcopy(records or [])

    def search(
        self,
        query: str,
        query_entities: dict[str, Any],
        permitted_scope: list[str],
        actor_context: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:

        normalized_query = query.lower()

        results = []

        for record in self.records:

            domain = record.get("domain")

            # Enforce the permitted data scope.
            if domain not in permitted_scope:
                continue

            # Match explicitly supplied entity filters.
            entity_match = True

            for key, value in query_entities.items():

                if value is None:
                    continue

                if key in record and str(record[key]) != str(value):
                    entity_match = False
                    break

            if not entity_match:
                continue

            # Simple text matching for mock retrieval.
            searchable_text = " ".join(
                str(value)
                for key, value in record.items()
                if key not in {"protected_fields"}
            ).lower()

            if (
                not normalized_query
                or normalized_query in searchable_text
                or any(
                    str(value).lower() in searchable_text
                    for value in query_entities.values()
                    if value is not None
                )
            ):
                results.append(deepcopy(record))

        return results


class RetrievalService:
    """
    S6 operational information retrieval service.

    Responsible for retrieving approved information
    and maintaining evidence source references.

    Authorization must be established before retrieval.
    """

    def __init__(
        self,
        provider: OperationalDataProvider | None = None,
    ):
        self.provider = provider or MockOperationalDataProvider()

    def retrieve(
        self,
        query: str,
        query_entities: dict[str, Any] | None = None,
        permitted_scope: list[str] | None = None,
        authorization_decision: str = "DENY",
        actor_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:

        # ---------------------------------------------
        # 1. Validate authorization
        # ---------------------------------------------

        if authorization_decision != "ALLOW":
            return {
                "status": "denied",
                "retrieved_records": [],
                "retrieval_sources": [],
                "error": "Operational data access was not authorized.",
            }

        # ---------------------------------------------
        # 2. Validate retrieval request
        # ---------------------------------------------

        if not isinstance(query, str) or not query.strip():
            return {
                "status": "error",
                "retrieved_records": [],
                "retrieval_sources": [],
                "error": "Retrieval query cannot be empty.",
            }

        query_entities = query_entities or {}
        permitted_scope = permitted_scope or []

        if not isinstance(query_entities, dict):
            return {
                "status": "error",
                "retrieved_records": [],
                "retrieval_sources": [],
                "error": "Query entities must be a dictionary.",
            }

        if not isinstance(permitted_scope, list):
            return {
                "status": "error",
                "retrieved_records": [],
                "retrieval_sources": [],
                "error": "Permitted scope must be a list.",
            }

        if not permitted_scope:
            return {
                "status": "denied",
                "retrieved_records": [],
                "retrieval_sources": [],
                "error": "No permitted data scope was provided.",
            }

        # ---------------------------------------------
        # 3. Retrieve approved records
        # ---------------------------------------------

        try:
            search_arguments = dict(
                query=query,
                query_entities=query_entities,
                permitted_scope=permitted_scope,
            )
            if actor_context is not None:
                search_arguments["actor_context"] = actor_context
            records = self.provider.search(**search_arguments)

        except Exception:
            return {
                "status": "error",
                "retrieved_records": [],
                "retrieval_sources": [],
                "error": "Operational data retrieval failed.",
            }

        # ---------------------------------------------
        # 4. Prepare evidence references
        # ---------------------------------------------

        sources = []

        for record in records:

            source_id = record.get("source_id")

            if not source_id:
                continue

            sources.append({
                "source_id": source_id,
                "source_type": record.get(
                    "source_type",
                    "operational_record",
                ),
                "source_name": record.get("source_name"),
                "record_id": record.get("record_id"),
                "description": record.get("description"),
                "reference": record.get("reference"),
                "retrieved_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            })

        # ---------------------------------------------
        # 5. Return retrieval result
        # ---------------------------------------------

        return {
            "status": "success" if records else "not_found",
            "retrieved_records": records,
            "retrieval_sources": sources,
            "retrieved_count": len(records),
            "retrieved_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "error": None,
        }


# ---------------------------------------------
# Default S6 retrieval service
# ---------------------------------------------

_retrieval_service = RetrievalService()


def get_retrieval_service() -> RetrievalService:
    """
    Returns the default S6 retrieval service.
    """

    return _retrieval_service
