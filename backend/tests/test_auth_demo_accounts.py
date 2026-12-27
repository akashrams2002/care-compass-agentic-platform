from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import auth, main


def demo_settings(*, enabled=True, production=False, local=True, raw=None):
    if raw is None:
        raw = '{"operator@example.test":{"password":"test-only-not-a-real-password","user":{"name":"Test Operator","role":"Administrator","employeeId":"TEST-1"}}}'
    return SimpleNamespace(
        node_env="production" if production else "development",
        carecompass_enable_demo_accounts=enabled,
        carecompass_demo_accounts_json=raw,
        carecompass_local_database_only=True,
        is_configured_local_database=local,
    )


def test_demo_accounts_are_disabled_by_default(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: demo_settings(enabled=False))
    assert auth.accounts_for_login() == {}


@pytest.mark.parametrize("settings", [
    demo_settings(production=True),
    demo_settings(local=False),
    demo_settings(raw="not-json"),
    demo_settings(raw='{"operator@example.test":{"password":"short","user":{"name":"Test","role":"Administrator","employeeId":"TEST-1"}}}'),
])
def test_demo_accounts_fail_closed_for_unsafe_or_invalid_configuration(monkeypatch, settings):
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    assert auth.accounts_for_login() == {}


def test_explicit_local_environment_account_preserves_login_flow(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: demo_settings())
    monkeypatch.setattr(main, "accounts_for_login", auth.accounts_for_login)

    result = main.login({"login": "OPERATOR@example.test", "password": "test-only-not-a-real-password"})

    assert result["user"]["role"] == "Administrator"
    assert result["user"]["employeeId"] == "TEST-1"
    assert result["access_token"]


def test_wrong_demo_password_keeps_existing_401_behavior(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: demo_settings())
    monkeypatch.setattr(main, "accounts_for_login", auth.accounts_for_login)
    with pytest.raises(HTTPException) as caught:
        main.login({"login": "operator@example.test", "password": "incorrect-test-value"})
    assert caught.value.status_code == 401
