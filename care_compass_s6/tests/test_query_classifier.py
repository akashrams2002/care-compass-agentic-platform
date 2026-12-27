
import pytest

from app.agents.query_classifier import QueryClassifier


@pytest.fixture(scope="module")
def classifier():
    return QueryClassifier()


@pytest.mark.parametrize(
    "query, expected_type",
    [
        (
            "What is the current operational status of device DEV-204?",
            "operational_question",
        ),
        (
            "Summarize case CASE-202.",
            "case_summary",
        ),
        (
            "Give me a summary of incident INC-305.",
            "incident_summary",
        ),
        (
            "Tell me a joke about a penguin.",
            "unknown",
        ),
    ],
)
def test_query_classification(
    classifier,
    query,
    expected_type,
):

    result = classifier.classify(query)

    print(f"\nQuery: {query}")
    print(f"Expected: {expected_type}")
    print(f"Actual: {result.query_type.value}")
    print(f"Confidence: {result.confidence}")

    assert result.query_type.value == expected_type

    assert 0.0 <= result.confidence <= 1.0

    assert result.query_intent


def test_operational_briefing_classification(classifier):

    result = classifier.classify(
        "Prepare an operational briefing for hospital H-101."
    )

    assert result.query_type.value == "operational_briefing"

    assert result.confidence >= 0.0

    print("\nOperational briefing classification passed.")
