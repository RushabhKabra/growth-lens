"""Hosting basics from Council 3 (engineer): API key, upload cap, audit log, input checks."""
import io

import pytest
from fastapi.testclient import TestClient

import api.main as main
from growthlens import audit

client = TestClient(main.app)


def test_api_key_required_when_set(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "s3cret")
    assert client.get("/api/overview").status_code == 401
    assert client.get("/api/overview", headers={"x-api-key": "wrong"}).status_code == 401
    assert client.get("/api/overview", headers={"x-api-key": "s3cret"}).status_code == 200
    assert client.get("/api/health").status_code == 200          # health stays open for the host's checks


def test_upload_cap(monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 1024)
    big = io.BytesIO(b"a,b\n" + b"1,2\n" * 1000)
    r = client.post("/api/hub/preview", files={"file": ("big.csv", big, "text/csv")})
    assert r.status_code == 413
    assert not list(main.PENDING.glob("*.csv")) or all(p.stat().st_size <= 1024 for p in main.PENDING.glob("*.csv"))


def test_bad_upload_id_rejected():
    r = client.post("/api/hub/commit", json={"upload_id": "../../etc", "filename": "x.csv",
                                             "source_type": "pos", "mapping": {}})
    assert r.status_code == 400


def test_actions_are_audited():
    client.post("/api/powerbi", headers={"x-gl-user": "test-user"})
    last = audit.recent(1)[0]
    assert last["action"] == "powerbi_export" and last["actor"] == "test-user"
    assert "rows" not in last or isinstance(last.get("rows"), int)
