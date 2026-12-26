"""Phase 3 of docs/SYSTEM_DESIGN.md: a load runs in a program of its own (growthlens/loads.py), and whatever happens
to that program, the live numbers and the uploaded file are safe."""
import os
import signal
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient
from test_versions import body, market, put_back, sales  # noqa: F401

from api import main
from growthlens import audit, config, db, loads, pipeline, snapshots, state, watch

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def no_load_left():
    yield
    with state.edit("load") as job:
        job.clear()


def until(test, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        now = client.get("/api/loads/current").json()
        if test(now):
            return now
        time.sleep(0.05)
    raise AssertionError(f"Still {now}")


def finished():
    return until(lambda j: j["status"] != "running")


def uploaded():
    return set(config.UPLOAD_DIR.glob("*/*"))


def test_a_file_loads_in_the_background(tmp_path, put_back):  # noqa: F811
    b, was = body(market(tmp_path, "2026-12-19")), db.live()
    t = time.time()
    r = client.post("/api/hub/commit", json={**b, "background": True})
    assert r.status_code == 202 and r.json()["status"] == "running" and time.time() - t < 2
    assert db.live() == was                                             # the old numbers until it is done
    r = client.post("/api/pipeline/run", json={"background": True})     # one at a time, and it says why
    assert r.status_code == 423 and "loading data already" in r.json()["detail"]
    assert client.post("/api/versions/use", json={"id": was.stem, "note": "x"}).status_code == 423
    seen = until(lambda j: j["step"])
    assert seen["step"] in seen["steps"] and seen["file"] == "vendor.csv" and "upload" not in seen
    end = finished()
    assert end["status"] == "done", end
    assert end["result"]["saved_to"].endswith(".csv") and client.get("/api/overview").json()["latest_week"] == "2026-12-19"
    assert next(e for e in audit.recent(5) if e["action"] == "file_loaded")["run_id"] == db.live().stem


def test_a_held_load_waits_for_a_reason(tmp_path, put_back):  # noqa: F811
    was, files = sales(), uploaded()
    client.post("/api/hub/commit", json={**body(market(tmp_path, "2026-12-12", times=100)), "background": True})
    held = finished()
    assert held["status"] == "held" and "2026-12-12" in held["error"] and sales() == was and uploaded() == files
    # an hour later the upload is still there, although others that old are tidied away
    kept = next(main.PENDING.glob(loads.waiting_upload()))
    old = time.time() - 2 * main.PENDING_TTL_SECONDS
    os.utime(kept, (old, old))
    main._clean_pending()
    assert kept.exists()

    assert client.post("/api/loads/approve", json={"id": held["id"], "note": " "}).status_code == 400
    assert client.post("/api/loads/approve", json={"id": "other", "note": "x"}).status_code == 404
    assert client.post("/api/loads/approve", json={"id": held["id"], "note": "vendor restated"}).status_code == 202
    assert finished()["status"] == "done" and sales() > was * 1.5
    assert next(e for e in audit.recent(5) if e["action"] == "published_anyway")["note"] == "vendor restated"


def test_a_load_that_is_killed_changes_nothing(tmp_path, put_back, monkeypatch):  # noqa: F811
    """As when memory runs out: the app says so at once, and the file is back where it was."""
    started = []
    real = subprocess.Popen
    monkeypatch.setattr(loads.subprocess, "Popen", lambda *a, **k: started.append(real(*a, **k)) or started[-1])
    was, files, live = sales(), uploaded(), db.live()
    b = body(market(tmp_path, "2026-12-19"))
    client.post("/api/hub/commit", json={**b, "background": True})
    until(lambda j: j["step"])                                          # the file has been moved in by now
    assert uploaded() != files
    started[0].send_signal(signal.SIGKILL)
    end = finished()
    assert end["status"] == "failed" and "stopped before it finished" in end["error"]
    for _ in range(50):                                                 # the file follows a moment later
        if uploaded() == files:
            break
        time.sleep(0.1)
    assert uploaded() == files and db.live() == live and sales() == was
    assert watch.ready()["last_load"]["result"] == "failed"
    client.post("/api/loads/dismiss", json={"id": end["id"]})
    assert client.get("/api/loads/current").json() is None
    assert client.post("/api/hub/commit", json={**b, "background": True}).status_code == 202      # and it can be tried again
    assert finished()["status"] == "done"


def test_a_load_lost_in_a_restart_is_noticed(tmp_path):
    """Nobody saw it die, because the whole computer or container restarted."""
    src, dest = tmp_path / "in.csv", config.UPLOAD_DIR / "syndicated" / "lost.csv"
    market(tmp_path, "2026-12-19", name="in.csv")
    snapshots.bring_in([(src, dest)])
    long_ago = time.time() - loads.SILENT - 5
    with state.edit("load") as job:
        job.update(id="lost", kind="rebuild", who="Sam", status="running", step=pipeline.STEPS[1], beat=long_ago, began=long_ago, started_at="x")
    assert client.get("/api/loads/current").json()["status"] == "failed"
    assert src.exists() and not dest.exists()


def test_a_file_that_did_go_live_is_not_taken_back(tmp_path, put_back):  # noqa: F811
    """It died after publishing and before it could say so."""
    src, dest = tmp_path / "in.csv", config.UPLOAD_DIR / "syndicated" / "live.csv"
    market(tmp_path, "2026-12-19", name="in.csv")
    snapshots.bring_in([(src, dest)])
    files = state.get("bringing_in")
    snapshots.keep_files()
    pipeline.run()
    with state.edit("bringing_in") as doc:
        doc.update(files)
    snapshots.take_back_files()
    assert dest.exists() and not state.get("bringing_in")


def test_a_failed_load_gives_the_reason(put_back):  # noqa: F811
    market(config.UPLOAD_DIR / "syndicated", "2027-12-11", name="typo.csv")
    client.post("/api/pipeline/run", json={"background": True})
    end = finished()
    assert end["status"] == "failed" and "typo.csv has dates in the future" in end["error"]


def test_a_load_that_dies_in_the_planner_leaves_no_version(monkeypatch):
    before = [v["id"] for v in snapshots.listing()]

    def die(_model):
        assert [v["id"] for v in snapshots.listing()] == before        # nothing to go back to yet
        raise KeyboardInterrupt
    monkeypatch.setattr(pipeline.prebuild, "ahead", die)
    with pytest.raises(KeyboardInterrupt):
        pipeline.run()
    assert [v["id"] for v in snapshots.listing()] == before


def test_the_worker_does_nothing_for_an_unknown_load():
    live = db.live()
    r = subprocess.run([sys.executable, "-m", "growthlens.loads", "nothing"], cwd=config.ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and db.live() == live


def test_viewers_cannot_answer_for_a_load():
    for path in ("/api/loads/approve", "/api/loads/dismiss"):
        assert main.ROLE_NEEDED[path] == "analyst"
    assert "/api/loads/approve" in main.OFF_IN_PUBLIC_DEMO


def test_two_exports_at_once_both_finish():
    from concurrent.futures import ThreadPoolExecutor

    from growthlens import powerbi
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: powerbi.run(), range(2))
    assert a == b and (config.EXPORT_DIR / "powerbi" / "growthlens_bi.duckdb").exists()
    assert not list(config.EXPORT_DIR.glob(".powerbi-*"))
