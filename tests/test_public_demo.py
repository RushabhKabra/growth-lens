"""The made-up demo on a public address (docs/FREE_HOSTING.md): what it refuses, and the models worked out ahead."""
import os
import shutil
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

import api.main as main
from growthlens import analytics, auth, config, db, planner, prebuild, seasonal, switching

KEY = "k" * 32


def start(**env):
    """Start the app in its own process, as a host would, and say what happened."""
    base = {k: v for k, v in os.environ.items() if not k.startswith("GL_") or k in ("GL_DATA_DIR", "GL_DB_PATH")}
    code = ("from fastapi.testclient import TestClient; from api.main import app\n"
            "with TestClient(app) as c:\n"
            "    print([c.get(p).status_code for p in ('/api/health', '/docs', '/openapi.json', '/api/overview')])")
    return subprocess.run([sys.executable, "-W", "ignore", "-c", code], cwd=config.ROOT, text=True, capture_output=True,
                          env={**base, "GL_PUBLIC_DEMO": "1", "GL_WARM": "0", **env})


def test_it_will_not_start_open():
    r = start()
    assert r.returncode != 0 and "GL_AUTH must be 'accounts'" in r.stderr and "GL_API_KEY must be set" in r.stderr
    assert "GL_SESSION_SECRET" in start(GL_AUTH="accounts", GL_API_KEY=KEY).stderr


def test_it_starts_locked_and_hides_the_api_documentation():
    r = start(GL_AUTH="accounts", GL_API_KEY=KEY, GL_SESSION_SECRET="s" * 40)
    assert r.returncode == 0 and "[200, 404, 404, 401]" in r.stdout, r.stderr[-2000:]


def test_it_will_not_serve_a_real_company(tmp_path):
    (tmp_path / "company.json").write_text('{"name": "Acme"}')
    r = start(GL_AUTH="accounts", GL_API_KEY=KEY, GL_SESSION_SECRET="s" * 40, GL_DATA_DIR=str(tmp_path),
              GL_DB_PATH=str(tmp_path / "m.duckdb"))
    assert r.returncode != 0 and "real company's data" in r.stderr


def test_no_files_and_no_rebuild(monkeypatch):
    c = TestClient(main.app)
    assert c.get("/api/hub/sources").json()["uploads"] is True
    monkeypatch.setattr(config, "PUBLIC_DEMO", True)
    assert c.get("/api/hub/sources").json()["uploads"] is False
    assert c.post("/api/hub/preview", files={"file": ("a.csv", b"a,b\n1,2")}).status_code == 403
    for path in ("/api/hub/check", "/api/hub/commit", "/api/pipeline/run", "/api/pipeline/run/"):
        assert c.post(path, json={}, follow_redirects=False).status_code == 403


@pytest.fixture
def accounts(monkeypatch, tmp_path):
    monkeypatch.setenv("GL_AUTH", "accounts")
    monkeypatch.setenv("GL_SESSION_SECRET", "x" * 40)
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    monkeypatch.setattr(auth, "_FAILS", {})
    auth.add_user("vera", "correct horse battery", "viewer")
    return TestClient(main.app)


def sign_in(c, who="vera", pw="correct horse battery", at="203.0.113.9"):
    return c.post("/api/auth/login", json={"username": who, "password": pw},
                  headers={"x-api-key": KEY, "x-gl-client": at}).status_code


def test_a_strangers_guesses_dont_lock_anyone_else_out(accounts, monkeypatch):
    monkeypatch.setattr(main, "API_KEY", KEY)
    for _ in range(auth.MAX_FAILS):
        assert sign_in(accounts, pw="a wrong guess") == 401
    assert sign_in(accounts) == 429                              # that visitor waits
    assert sign_in(accounts, at="198.51.100.4") == 200           # the owner of the name doesn't


def test_guessing_from_many_addresses_still_stops(accounts, monkeypatch):
    monkeypatch.setattr(main, "API_KEY", KEY)
    monkeypatch.setattr(auth, "MAX_FAILS_WIDE", 8)
    codes = [sign_in(accounts, pw="a wrong guess", at=f"198.51.100.{i}") for i in range(10)]
    assert codes == [401] * 8 + [429] * 2


def test_an_address_is_believed_only_from_the_web_server(accounts):
    codes = [sign_in(accounts, pw="a wrong guess", at=f"198.51.100.{i}") for i in range(auth.MAX_FAILS + 1)]
    assert codes[-1] == 429                                      # no API key set: the header is ignored


def test_the_database_keeps_to_its_limits(monkeypatch, tmp_path):
    monkeypatch.setenv("GL_DB_MEMORY_MB", "160")
    monkeypatch.setenv("GL_DB_THREADS", "1")
    con = db.connect(path=tmp_path / "x.duckdb")
    try:
        assert con.execute("SELECT current_setting('threads')").fetchone()[0] == 1
        assert con.execute("SELECT current_setting('memory_limit')").fetchone()[0].startswith("152.5")     # 160 MB in MiB
    finally:
        con.close()


def test_prebuilt_models_give_the_same_plan_without_the_work(monkeypatch, tmp_path):
    copy = tmp_path / "m.duckdb"
    shutil.copyfile(config.DB_PATH, copy)
    monkeypatch.setattr(config, "DB_PATH", copy)
    monkeypatch.setattr(prebuild, "PATH", tmp_path / "models.pkl")
    want = planner.plan()
    prebuild.save()
    os.utime(copy, (1_700_000_000, 1_700_000_000))               # a deploy may change the file's time
    for c in (switching._CACHE, analytics._PORTFOLIO_CACHE, seasonal._CACHE, planner._CACHE):
        monkeypatch.setitem(c, "x", None)
        c.clear()
    assert prebuild.load()
    monkeypatch.setattr(planner, "response_curves", lambda: pytest.fail("worked out again"))
    monkeypatch.setattr(analytics, "promo_events", lambda *a, **k: pytest.fail("worked out again"))
    got = planner.plan()
    assert got["summary"] == want["summary"] and got["slots"] == want["slots"]

    monkeypatch.setattr(prebuild, "_fingerprint", lambda: "other data or code")
    assert not prebuild.load()
    (tmp_path / "models.pkl").write_bytes(b"half a file")
    assert not prebuild.load()


def test_simultaneous_first_visits_read_the_company_once(monkeypatch):
    """Several requests arrive together after a start. They must share one answer, not clear each other's."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from growthlens import company
    reads, real = [], company._read
    monkeypatch.setattr(company, "_read", lambda: (reads.append(1), time.sleep(0.05), real())[-1])
    company._CACHE.clear()
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda _: company.profile()["name"], range(8)))
    assert len(set(got)) == 1 and len(reads) == 1
