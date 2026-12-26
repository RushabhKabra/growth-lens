"""Phase 1 of docs/SYSTEM_DESIGN.md: a wrong date can't move every number, two rebuilds don't collide, a question
can't run forever, and an upload doesn't stop the app for everybody else."""
import asyncio
import os
import shutil
import subprocess
import sys
import threading
import time

import duckdb
import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import config, filecheck, mapping, nlq, pipeline, weekly

client = TestClient(app)
RUNAWAY = ("SELECT sum(a.dollars * b.units + c.units) AS x FROM v_sales a, v_sales b, v_sales c "
           "WHERE a.units + b.units <> c.units")


def market(folder, *weeks, name="market.csv"):
    """The last row of the demo's market data, once for each week given."""
    row = pd.read_csv(config.RAW_DIR / "syndicated_market.csv", dtype=str).tail(1)
    folder.mkdir(parents=True, exist_ok=True)
    pd.concat([row.assign(**{"Period Ending": w}) for w in weeks]).to_csv(folder / name, index=False)
    return folder / name


def held(path):
    mapped, prop = mapping.map_file(path, save=False)
    return filecheck.holds(mapped, prop["source_type"])


def body(path):
    with path.open("rb") as fh:
        p = client.post("/api/hub/preview", files={"file": (path.name, fh, "text/csv")}).json()
    return {"upload_id": p["upload_id"], "filename": path.name, "source_type": p["proposal"]["source_type"],
            "mapping": {f: m["column"] for f, m in p["proposal"]["mapping"].items()}}


def model():
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    try:
        return con.execute("SELECT max(week_ending), count(*), (SELECT round(sum(dollars)) FROM v_sales "
                           "WHERE l52_bucket = 'L52') FROM dim_week").fetchall()[0]
    finally:
        con.close()


# ------------------------------------------------------------------ dates (tests run as of 2026-12-20)
@pytest.mark.parametrize("week,reason,approvable", [
    ("2026-12-12", None, False),                          # a week already loaded
    ("2026-12-19", None, False),                          # the next one
    ("2026-12-26", None, False),                          # the week in progress
    ("2027-01-02", "in the future", False),
    ("2027-12-11", "in the future", False),               # one mistyped year
    ("2016-12-10", "weeks with no market data", True),
])
def test_which_weeks_hold_a_file(tmp_path, week, reason, approvable):
    h = held(market(tmp_path, "2026-12-12", week))
    assert h["approvable"] is approvable
    assert (reason in h["hold"][0]) if reason else h["hold"] == []


def test_the_hub_refuses_a_future_week_even_if_somebody_approves_it(tmp_path):
    before = model()
    b = body(market(tmp_path, "2026-12-12", "2027-12-11"))
    assert "2027-12-11" in client.post("/api/hub/check", json=b).json()["hold"][0]
    r = client.post("/api/hub/commit", json={**b, "approve_gap": True})
    assert r.status_code == 400 and "2027-12-11" in r.json()["detail"]
    assert model() == before


def test_a_gap_loads_only_when_a_person_confirms_it(tmp_path):
    before = set((config.UPLOAD_DIR / "syndicated").glob("*"))
    b = body(market(tmp_path, "2024-06-15"))
    assert client.post("/api/hub/commit", json=b).status_code == 400
    try:
        r = client.post("/api/hub/commit", json={**b, "approve_gap": True})
        assert r.status_code == 422 and "Data issues would go from" in r.json()["detail"]    # half a year of missing weeks
        assert client.post("/api/hub/commit", json={**b, "approve_gap": True, "approve_note": "older history"}).status_code == 200
        assert held(market(tmp_path, "2024-06-15"))["hold"] == []        # approved once, not asked again
    finally:
        for p in set((config.UPLOAD_DIR / "syndicated").glob("*")) - before:
            p.unlink()
        pipeline.run("test clean-up")                                # its week goes away again


def test_monday_run_holds_a_wrong_date(tmp_path):
    path = market(config.INBOX_DIR, "2026-12-12", "2027-12-11", name="typo.csv")
    try:
        out = weekly.sort_inbox()
        assert out["loaded"] == [] and "2027-12-11" in out["needs_mapping"][0]["reason"]
        assert path.exists()
    finally:
        path.unlink()


def test_a_wrong_date_put_straight_in_the_folder_stops_the_build():
    before = model()
    path = market(config.UPLOAD_DIR / "syndicated", "2027-12-11", name="typo.csv")
    try:
        with pytest.raises(ValueError, match="typo.csv has dates in the future: 2027-12-11"):
            pipeline.run()
        assert model() == before
    finally:
        path.unlink()


def test_a_failed_monday_build_puts_the_files_back(monkeypatch):
    path = market(config.INBOX_DIR, "2026-12-12", name="good.csv")

    def fail(*_):
        raise RuntimeError("no space left")
    monkeypatch.setattr(pipeline, "_build", fail)
    try:
        with pytest.raises(RuntimeError):
            weekly.run()
        assert path.exists() and not list((config.UPLOAD_DIR / "syndicated").glob("*good.csv"))
    finally:
        path.unlink()


# ------------------------------------------------------------------ two programs rebuilding
def test_two_programs_can_rebuild_at_the_same_time(tmp_path):
    shutil.copytree(config.RAW_DIR, tmp_path / "raw")
    env = {**os.environ, "GL_DATA_DIR": str(tmp_path), "GL_DB_PATH": str(tmp_path / "gl.duckdb"),
           "PYTHONPATH": str(config.ROOT)}
    wait_then_run = ("import sys, time; from growthlens import pipeline; print('ready', flush=True); "
                     "sys.stdin.readline(); pipeline.run()")
    jobs = [subprocess.Popen([sys.executable, "-c", wait_then_run], env=env, text=True, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(3)]
    for j in jobs:
        assert j.stdout.readline() == "ready\n"
    for j in jobs:
        j.stdin.write("go\n")
        j.stdin.flush()
    for j in jobs:
        _, err = j.communicate(timeout=120)
        assert j.returncode == 0, err[-500:]
    assert (tmp_path / "gl.duckdb").exists() and not list(tmp_path.glob("*.building*"))


# ------------------------------------------------------------------ questions
def test_a_runaway_question_is_stopped(monkeypatch):
    monkeypatch.setattr(nlq, "MAX_SECONDS", 1)
    start = time.time()
    r = client.post("/api/ask", json={"question": "x", "sql": RUNAWAY})
    assert r.status_code == 422 and "Stopped after 1 seconds" in r.json()["detail"]
    assert time.time() - start < 10
    assert client.post("/api/ask", json={"question": "share by brand"}).status_code == 200     # its place is free again


def test_a_question_that_needs_too_much_memory_is_stopped(monkeypatch):
    monkeypatch.setattr(nlq, "MEMORY_MB", 40)
    with pytest.raises(nlq.TooSlow, match="memory"):
        nlq.run_limited("SELECT a.upc, b.upc AS u2, a.week_ending, b.dollars FROM v_sales a, v_sales b "
                        "ORDER BY a.dollars * b.dollars, a.units LIMIT 100000000", 500)


def test_only_so_many_questions_run_at_once(monkeypatch):
    monkeypatch.setattr(nlq, "MAX_SECONDS", 5)
    slow = [threading.Thread(target=lambda: pytest.raises(nlq.TooSlow, nlq.run_limited, RUNAWAY, 1))
            for _ in range(nlq.MAX_AT_ONCE)]
    for t in slow:
        t.start()
    time.sleep(.5)
    r = client.post("/api/ask", json={"question": "share by brand"})
    for t in slow:
        t.join()
    assert r.status_code == 429


# ------------------------------------------------------------------ uploads
def test_reading_an_upload_does_not_stop_other_requests(monkeypatch, tmp_path):
    read = mapping.read_any
    monkeypatch.setattr(mapping, "read_any", lambda p: (time.sleep(2), read(p))[1])        # a big Excel file

    async def both():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            start = time.time()                    # before the upload: a blocked app also blocks the sleep below
            upload = asyncio.create_task(c.post("/api/hub/preview", files={"file": (
                "m.csv", market(tmp_path, "2026-12-12").read_bytes(), "text/csv")}))
            await asyncio.sleep(.3)
            assert (await c.get("/api/health")).status_code == 200
            waited = time.time() - start
            assert (await upload).status_code == 200
            return waited
    assert asyncio.run(both()) < 1.5
