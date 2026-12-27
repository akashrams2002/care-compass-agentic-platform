
import pytest

from app.services.gemini_service import (
    GeminiService,
    GeminiServiceError,
)


class MockGeminiResponse:
    def __init__(self, text):
        self.text = text


class MockGeminiModels:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.last_model = None
        self.last_prompt = None

    def generate_content(self, model, contents):
        self.last_model = model
        self.last_prompt = contents

        if self.error:
            raise self.error

        return self.response


class MockGeminiClient:
    def __init__(self, response=None, error=None):
        self.models = MockGeminiModels(response, error)


@pytest.fixture
def gemini_service():
    client = MockGeminiClient(
        response=MockGeminiResponse(
            "The recommendation is based on the supplied evidence."
        )
    )

    return GeminiService(client=client)


def test_successful_explanation_generation(gemini_service):
    prompt = "Explain the supplied risk factors."

    result = gemini_service.generate_explanation(prompt)

    assert result == (
        "The recommendation is based on the supplied evidence."
    )

    assert (
        gemini_service.client.models.last_prompt == prompt
    )

    assert (
        gemini_service.client.models.last_model
        == gemini_service.model
    )


def test_empty_prompt_rejected(gemini_service):
    with pytest.raises(ValueError):
        gemini_service.generate_explanation("")


def test_empty_gemini_response_rejected():
    client = MockGeminiClient(
        response=MockGeminiResponse("")
    )

    service = GeminiService(client=client)

    with pytest.raises(GeminiServiceError):
        service.generate_explanation(
            "Explain the recommendation."
        )


def test_gemini_api_exception_handled():
    client = MockGeminiClient(
        error=RuntimeError(
            "Simulated Gemini API failure"
        )
    )

    service = GeminiService(client=client)

    with pytest.raises(
        GeminiServiceError,
        match="Gemini explanation generation failed"
    ):
        service.generate_explanation(
            "Explain the supplied factors."
        )


def test_whitespace_prompt_rejected(gemini_service):
    with pytest.raises(ValueError):
        gemini_service.generate_explanation("   ")
