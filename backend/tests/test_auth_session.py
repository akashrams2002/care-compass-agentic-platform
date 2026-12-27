import asyncio
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from fastapi import HTTPException, Request

from app import auth
from app.routes import mutations


def make_request(token):
    return Request({
        "type": "http",
        "http_version": "1.1",
        "method": "PATCH",
        "scheme": "http",
        "path": "/api/data/patients/PAT000001",
        "raw_path": b"/api/data/patients/PAT000001",
        "query_string": b"",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    })


class FakeCursor:
    def __init__(self):
        self.calls = []
        self.before = {"patient_id": "PAT000001", "assigned_nurse_id": "NUR0001"}
        self.after = {"patient_id": "PAT000001", "assigned_nurse_id": "NUR00002"}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=None):
        self.calls.append((query, params))

    def fetchone(self):
        if len(self.calls) == 1:
            return self.before
        if len(self.calls) == 2:
            return self.after
        return None


class FakeConnection:
    def __init__(self):
        self.cursor_instance = FakeCursor()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    @contextmanager
    def transaction(self):
        yield self

    def cursor(self, **_kwargs):
        return self.cursor_instance


class FakePool:
    def __init__(self):
        self.connection_instance = FakeConnection()

    @contextmanager
    def connection(self):
        yield self.connection_instance


class AuthSessionTests(unittest.TestCase):
    def test_current_secret_token_reaches_protected_reassignment_update(self):
        pool = FakePool()
        with patch.object(auth, "_secret", b"centralized test session secret"):
            token = auth.issue_token({
                "name": "Emily Carter",
                "role": "Head Nurse",
                "employeeId": "NUR0001",
            })
            actor = auth.get_actor(make_request(token))
            self.assertEqual(actor["role"], "Head Nurse")
            with patch.object(mutations, "get_db_pool", return_value=pool):
                result = asyncio.run(mutations.update_record(
                    "patients",
                    "PAT000001",
                    make_request(token),
                    {"assigned_nurse_id": "NUR00002"},
                ))

        self.assertEqual(result["row"]["assigned_nurse_id"], "NUR00002")
        self.assertEqual(len(pool.connection_instance.cursor_instance.calls), 3)
        self.assertEqual(
            pool.connection_instance.cursor_instance.calls[1][1],
            ["NUR00002", "PAT000001"],
        )

    def test_token_from_previous_signing_secret_is_rejected(self):
        user = {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}
        with patch.object(auth, "_secret", b"previous signing secret"):
            old_token = auth.issue_token(user)
        with patch.object(auth, "_secret", b"centralized signing secret"):
            with self.assertRaises(HTTPException) as caught:
                auth.get_actor(make_request(old_token))

        self.assertEqual(caught.exception.status_code, 401)
        self.assertEqual(caught.exception.detail, "Session expired or invalid")


if __name__ == "__main__":
    unittest.main()
