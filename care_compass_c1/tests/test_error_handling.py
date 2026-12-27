from types import SimpleNamespace

from app.graph.nodes import (
    classification_node,
    workflow_selection_node,
    route_after_classification,
    route_after_workflow_selection,
)


class FakeClassifier:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def invoke(self, prompt):
        if self.error:
            raise self.error

        return self.result


def test_empty_request_is_rejected():

    result = classification_node({
        "user_input": ""
    })

    assert result["status"] == "invalid_input"
    assert result["route_outcome"] == "REJECTED"
    assert result["clarification_required"] is False


def test_classifier_api_error_is_handled(monkeypatch):

    monkeypatch.setattr(
        "app.graph.nodes.get_cached_classifier",
        lambda: FakeClassifier(error=RuntimeError("API unavailable"))
    )

    result = classification_node({
        "user_input": "Identify affected patients."
    })

    assert result["status"] == "classification_error"
    assert result["route_outcome"] == "ERROR"
    assert result["error_message"]


def test_invalid_classifier_response_is_handled(monkeypatch):

    monkeypatch.setattr(
        "app.graph.nodes.get_cached_classifier",
        lambda: FakeClassifier(result=object())
    )

    result = classification_node({
        "user_input": "Identify affected patients."
    })

    assert result["status"] == "invalid_classification"
    assert result["route_outcome"] == "ERROR"


def test_low_confidence_request_requires_clarification():

    result = workflow_selection_node({
        "domain": "medical_devices",
        "intent": "device_recall",
        "confidence": 0.40,
    })

    assert result["status"] == "low_confidence"
    assert result["route_outcome"] == "CLARIFICATION_REQUIRED"
    assert result["clarification_required"] is True
    assert result["clarification_message"]


def test_unmatched_workflow_uses_fallback(monkeypatch):

    monkeypatch.setattr(
        "app.graph.nodes.select_workflow",
        lambda domain, intent: None
    )

    result = workflow_selection_node({
        "domain": "unknown_domain",
        "intent": "unknown_intent",
        "confidence": 0.95,
    })

    assert result["status"] == "no_matching_workflow"
    assert result["route_outcome"] == "FALLBACK"
    assert result["selected_workflow"] == ""
    assert result["fallback_message"]


def test_workflow_selection_error_is_handled(monkeypatch):

    def raise_error(domain, intent):
        raise RuntimeError("Configuration unavailable")

    monkeypatch.setattr(
        "app.graph.nodes.select_workflow",
        raise_error
    )

    result = workflow_selection_node({
        "domain": "medical_devices",
        "intent": "device_recall",
        "confidence": 0.95,
    })

    assert result["status"] == "workflow_selection_error"
    assert result["route_outcome"] == "ERROR"


def test_invalid_classification_routes_to_decision():

    result = route_after_classification({
        "status": "classification_error"
    })

    assert result == "routing_decision"


def test_missing_workflow_routes_to_decision():

    result = route_after_workflow_selection({
        "selected_workflow": ""
    })

    assert result == "routing_decision"