from fastapi import HTTPException, Request
import pytest

from app.routes import s6_recall


def request_context():
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": "http", "path": "/api/s6/scopes", "raw_path": b"/api/s6/scopes", "query_string": b"", "headers": [], "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8000)})


def test_scope_endpoint_returns_only_actor_role_allowlist(monkeypatch):
    monkeypatch.setattr(s6_recall, "get_actor", lambda _request: {"role": "Nurse", "nurseId": "NUR-17"})
    result = s6_recall.recall_scopes(request_context())
    assert result == {"scopes": ["device_alarms", "devices", "facilities", "my_care", "patient_alerts", "therapy"]}


@pytest.mark.parametrize("actor", [{"role": "Unknown"}, {"role": "Nurse"}])
def test_scope_endpoint_denies_unknown_roles_or_missing_nurse_id(monkeypatch, actor):
    monkeypatch.setattr(s6_recall, "get_actor", lambda _request: actor)
    with pytest.raises(HTTPException) as caught:
        s6_recall.recall_scopes(request_context())
    assert caught.value.status_code == 403


def test_scope_endpoint_uses_existing_authentication_failure(monkeypatch):
    def fail(_request):
        raise HTTPException(status_code=401, detail="Sign in required")
    monkeypatch.setattr(s6_recall, "get_actor", fail)
    with pytest.raises(HTTPException) as caught:
        s6_recall.recall_scopes(request_context())
    assert caught.value.status_code == 401
