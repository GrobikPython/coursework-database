import os

import pytest
from fastapi.testclient import TestClient

from app.main import app

URL = os.getenv("UK_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Set UK_TEST_URL to a running test instance")


@pytest.mark.parametrize("role", ["viewer", "operator", "admin"])
def test_permissions_and_reports(role):
    with TestClient(app, follow_redirects=False) as browser:
        assert browser.get("/reports").status_code == 401
        assert browser.post("/login", data={"login": role, "password": role + "123"}).status_code == 303
        assert browser.get("/records/buildings").status_code == (200 if role == "operator" else 403)
        assert browser.get("/records/users").status_code == (200 if role == "admin" else 403)
        assert browser.get("/backups").status_code == (200 if role == "admin" else 403)
        for kind in ("debts", "billing", "payments", "readings", "requests"):
            query = {"kind": kind, "start": "2026-01-01", "end": "2026-12-31"}
            result = browser.get("/reports", params={**query, "export": "json"})
            assert result.json()["metadata"]["Пользователь"] == role
            assert result.json()["rows"]
            result = browser.get("/reports", params={**query, "export": "csv"})
            assert result.content.startswith(b"\xef\xbb\xbf")
        assert browser.post("/logout").status_code == 303
        assert browser.get("/reports").status_code == 401
