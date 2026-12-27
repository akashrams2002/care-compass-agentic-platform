from types import SimpleNamespace
import os
import unittest
from unittest.mock import patch

LOCAL_DATABASE_URL = "postgresql://local:local@127.0.0.1:55432/care_compass_local"
os.environ.update({
    "DATABASE_URL": LOCAL_DATABASE_URL,
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "55432",
    "DB_NAME": "care_compass_local",
    "DB_USER": "local",
    "DB_PASSWORD": "local",
    "PGSSLMODE": "disable",
    "BACKEND_HOST": "127.0.0.1",
    "BACKEND_PORT": "8000",
    "FRONTEND_HOST": "127.0.0.1",
    "FRONTEND_PORT": "5173",
    "VITE_API_URL": "http://127.0.0.1:8000",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
    "CARECOMPASS_SESSION_SECRET": "unit-test-session-secret",
    "CARECOMPASS_LOCAL_DATABASE_ONLY": "true",
    "NODE_ENV": "development",
})

from app import gemini_provider
from app.config import Settings
from app.routes.sarah_copilot import _minimize_model_context


class FakePart:
    @staticmethod
    def from_text(*, text):
        return {"text": text}

    @staticmethod
    def from_function_response(*, name, response):
        return {"function_response": {"name": name, **response}}


class FakeTypes:
    Part = FakePart
    FunctionDeclaration = staticmethod(lambda **kwargs: kwargs)
    Tool = staticmethod(lambda **kwargs: kwargs)
    HttpOptions = staticmethod(lambda **kwargs: kwargs)
    HttpRetryOptions = staticmethod(lambda **kwargs: kwargs)
    AutomaticFunctionCallingConfig = staticmethod(lambda **kwargs: kwargs)
    GenerateContentConfig = staticmethod(lambda **kwargs: kwargs)
    Content = staticmethod(lambda **kwargs: kwargs)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.closed = False
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self):
        self.closed = True


def _response(text=None, function_calls=None):
    calls = function_calls or []
    content = {"role": "model", "parts": [{"function_call": call} for call in calls]}
    return SimpleNamespace(
        text=text,
        function_calls=calls,
        candidates=[SimpleNamespace(content=content)],
    )


def _tool_spec():
    return [{"type": "function", "function": {
        "name": "search_care_compass_data",
        "description": "Search authorized records.",
        "parameters": {"type": "object", "properties": {"dataset": {"type": "string"}},
                       "required": ["dataset"], "additionalProperties": False},
    }}]


def _install_fake_client(monkeypatch, client):
    fake_genai = SimpleNamespace(Client=lambda **kwargs: client)
    monkeypatch.setattr(gemini_provider, "_load_sdk", lambda: (fake_genai, FakeTypes))


class GeminiIntegrationTests(unittest.TestCase):
    def install_fake_client(self, client):
        fake_genai = SimpleNamespace(Client=lambda **kwargs: client)
        self.sdk_patch = patch.object(gemini_provider, "_load_sdk", return_value=(fake_genai, FakeTypes))
        self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)

    def test_local_gemini_gate_is_disabled_by_default(self):
        settings = Settings(database_url=LOCAL_DATABASE_URL, gemini_api_key="unit-test-api-key")
        self.assertFalse(settings.gemini_enabled_for_local)

    def test_local_gemini_gate_requires_key_and_exact_local_nonproduction(self):
        with patch.dict(os.environ, {"NODE_ENV": "development"}):
            settings = Settings(
                database_url=LOCAL_DATABASE_URL,
                carecompass_enable_gemini=True,
                gemini_api_key="unit-test-api-key",
            )
            self.assertTrue(settings.gemini_enabled_for_local)
            self.assertFalse(Settings(
                database_url=LOCAL_DATABASE_URL,
                carecompass_enable_gemini=True,
                gemini_api_key="",
            ).gemini_enabled_for_local)
            remote_settings = Settings(
                database_url="postgresql://remote:remote@db.example.com:5432/care_compass",
                db_host="db.example.com",
                db_port=5432,
                db_name="care_compass",
                db_user="remote",
                db_password="remote",
                carecompass_enable_gemini=True,
                gemini_api_key="unit-test-api-key",
            )
            self.assertFalse(remote_settings.gemini_enabled_for_local)
        with patch.dict(os.environ, {"NODE_ENV": "production"}):
            production_settings = Settings(
                database_url=LOCAL_DATABASE_URL,
                carecompass_enable_gemini=True,
                gemini_api_key="unit-test-api-key",
            )
            self.assertFalse(production_settings.gemini_enabled_for_local)

    def test_text_response_uses_configured_model_and_closes_client(self):
        client = FakeClient([_response(text="Hello, I can help.")])
        self.install_fake_client(client)

        def unexpected_tool(*_):
            self.fail("No tool was expected")

        answer, invoked = gemini_provider.generate_with_tools(
            api_key="unit-test-api-key", model="gemini-test-model",
            system_instruction="Use verified data.",
            messages=[{"role": "user", "content": "Hello"}],
            tools=_tool_spec(), tool_executor=unexpected_tool,
        )

        self.assertEqual(answer, "Hello, I can help.")
        self.assertEqual(invoked, [])
        self.assertEqual(client.calls[0]["model"], "gemini-test-model")
        self.assertEqual(client.calls[0]["config"]["system_instruction"], "Use verified data.")
        self.assertTrue(client.calls[0]["config"]["automatic_function_calling"]["disable"])
        self.assertTrue(client.closed)

    def test_installed_google_sdk_accepts_tool_schema_and_turns(self):
        _, types = gemini_provider._load_sdk()
        tool_declarations = gemini_provider._tool_declarations(types, _tool_spec())
        config = types.GenerateContentConfig(
            system_instruction="Use verified data.",
            tools=tool_declarations,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=1200,
        )
        history = gemini_provider._history_content(types, [
            {"role": "assistant", "content": "Welcome."},
            {"role": "user", "content": "Any open alerts?"},
        ])
        function_response = types.Content(
            role="tool",
            parts=[types.Part.from_function_response(
                name="search_care_compass_data",
                response={"result": {"count": 2}},
            )],
        )

        self.assertEqual(len(config.tools[0].function_declarations), 1)
        self.assertEqual(history[0].role, "user")
        self.assertEqual(function_response.role, "tool")

    def test_function_call_runs_only_backend_tool_then_returns_final_text(self):
        call = SimpleNamespace(name="search_care_compass_data", args={"dataset": "patient_alerts"})
        client = FakeClient([
            _response(function_calls=[call]),
            _response(text="There are two verified open alerts."),
        ])
        self.install_fake_client(client)
        executed = []

        def executor(name, args):
            executed.append((name, args))
            return {"dataset": args["dataset"], "count": 2}, "Care Compass records: open patient risks"

        answer, invoked = gemini_provider.generate_with_tools(
            api_key="unit-test-api-key", model="gemini-test-model",
            system_instruction="Use tools for current data.",
            messages=[{"role": "user", "content": "Any open alerts?"}],
            tools=_tool_spec(), tool_executor=executor,
        )

        self.assertEqual(answer, "There are two verified open alerts.")
        self.assertEqual(executed, [("search_care_compass_data", {"dataset": "patient_alerts"})])
        self.assertEqual(invoked, ["Care Compass records: open patient risks"])
        self.assertEqual(client.calls[1]["contents"][-1]["parts"][0]["function_response"]["result"]["count"], 2)
        self.assertTrue(client.closed)

    def test_timeout_and_rate_limit_are_safely_classified(self):
        timeout_client = FakeClient([TimeoutError("private request detail")])
        self.install_fake_client(timeout_client)
        with self.assertRaises(gemini_provider.GeminiTimedOut) as timeout_error:
            gemini_provider.generate_with_tools(
                api_key="unit-test-api-key", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
            )
        self.assertNotIn("private request detail", str(timeout_error.exception))
        self.assertTrue(timeout_client.closed)

        rate_error = RuntimeError("private rate limit detail")
        rate_error.code = 429
        rate_client = FakeClient([rate_error, rate_error, rate_error])
        self.install_fake_client(rate_client)
        with patch.object(gemini_provider.time, "sleep"):
            with self.assertRaises(gemini_provider.GeminiRateLimited) as rate_exception:
                gemini_provider.generate_with_tools(
                    api_key="unit-test-api-key", model="gemini-test-model",
                    system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                    tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
                )
        self.assertNotIn("private rate limit detail", str(rate_exception.exception))
        self.assertTrue(rate_client.closed)

    def test_transient_503_retries_twice_then_succeeds_without_replaying_tools(self):
        error_one = RuntimeError("temporary provider failure")
        error_one.code = 503
        error_two = RuntimeError("temporary provider failure")
        error_two.code = 503
        client = FakeClient([error_one, error_two, _response(text="Recovered")])
        self.install_fake_client(client)
        tool_calls = []
        with patch.object(gemini_provider.time, "sleep") as sleep:
            answer, invoked = gemini_provider.generate_with_tools(
                api_key="unit-test-api-key", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *args: tool_calls.append(args),
            )
        self.assertEqual(answer, "Recovered")
        self.assertEqual(len(client.calls), 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 1.0])
        self.assertEqual(tool_calls, [])

    def test_permanent_400_is_not_retried(self):
        error = RuntimeError("invalid request")
        error.code = 400
        client = FakeClient([error, _response(text="must not be reached")])
        self.install_fake_client(client)
        with patch.object(gemini_provider.time, "sleep") as sleep:
            with self.assertRaises(gemini_provider.GeminiProviderError):
                gemini_provider.generate_with_tools(
                    api_key="unit-test-api-key", model="gemini-test-model",
                    system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                    tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
                )
        self.assertEqual(len(client.calls), 1)
        sleep.assert_not_called()

    def test_provider_context_omits_direct_identifiers_and_bounds_rows(self):
        result = _minimize_model_context({
            "records": [{"patient_id": f"P{i}", "name": f"Patient {i}", "phone": "withheld"} for i in range(15)],
            "notes": "withheld",
        })
        self.assertEqual(len(result["records"]), 12)
        self.assertEqual(result["records_omitted_count"], 3)
        self.assertTrue(all("phone" not in row for row in result["records"]))
        self.assertNotIn("notes", result)


if __name__ == "__main__":
    unittest.main()
