"""Phase 2 of docs/SYSTEM_DESIGN.md: numbers that look wrong don't go live, a version can be put back, and what
people typed in survives rebuilds, other programs and a lost disk."""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import analytics, anydata, anyview, audit, auth, backup, config, db, pipeline, planner, prebuild, register, shared, snapshots, state, watch

client = TestClient(app)


def market(folder, week, times=1.0, rows=None, name="vendor.csv"):
    """The latest demo week for every item and retailer, dated `week`, with sales multiplied."""
    d = pd.read_csv(config.RAW_DIR / "syndicated_market.csv", dtype=str)
    d = d[d["Period Ending"] == "W/E 12/12/26"].head(rows)
    folder.mkdir(parents=True, exist_ok=True)
    d.assign(**{"Period Ending": week, "Dollar Sales": (d["Dollar Sales"].astype(float) * times).round(2)}).to_csv(folder / name, index=False)
    return folder / name


def body(path):
    with path.open("rb") as fh:
        p = client.post("/api/hub/preview", files={"file": (path.name, fh, "text/csv")}).json()
    return {"upload_id": p["upload_id"], "filename": path.name, "source_type": p["proposal"]["source_type"],
            "mapping": {f: m["column"] for f, m in p["proposal"]["mapping"].items()}}


def sales():
    return round(client.get("/api/overview").json()["our_dollars_l52"])


@pytest.fixture
def put_back():
    """Leave the shared test data as it was."""
    before = set(config.UPLOAD_DIR.glob("*/*"))
    yield
    for p in set(config.UPLOAD_DIR.glob("*/*")) - before:
        p.unlink()
    shutil.rmtree(config.DATA_DIR / "held", ignore_errors=True)
    pipeline.run("test clean-up")


# ------------------------------------------------------------------ the check before publishing
def test_wrong_numbers_wait_for_a_person_then_can_be_undone(tmp_path, put_back):
    good, was, issues = db.live().stem, sales(), register.load()
    b = body(market(tmp_path, "2026-12-12", times=100))
    r = client.post("/api/hub/commit", json=b)
    assert r.status_code == 422 and r.json()["approvable"] and "2026-12-12" in r.json()["detail"], r.text
    assert sales() == was and db.live().stem == good and register.load() == issues      # nothing moved
    assert state.get("last_load")["result"] == "held"
    assert client.post("/api/hub/commit", json={**b, "approve_note": "   "}).status_code == 422     # a note is needed

    assert client.post("/api/hub/commit", json={**b, "approve_note": "vendor restated"}).status_code == 200
    assert sales() > was * 1.5
    assert next(e for e in audit.recent(5) if e["action"] == "published_anyway")["note"] == "vendor restated"

    # go back: the numbers return, and the file is put aside so the next rebuild doesn't bring it in again
    assert client.post("/api/versions/use", json={"id": good, "note": ""}).status_code == 400
    r = client.post("/api/versions/use", json={"id": good, "note": "it was wrong after all"}).json()
    assert len(r["put_aside"]) == 1 and sales() == was
    assert next(v for v in client.get("/api/versions").json() if v["live"])["id"] == good
    pipeline.run()
    assert sales() == was

    # and forward again: the file comes back with it
    wrong = next(v["id"] for v in snapshots.listing() if v.get("approved"))
    assert snapshots.use(wrong, "checked with the vendor", "test")["brought_back"] == r["put_aside"]
    assert sales() > was * 1.5


@pytest.mark.parametrize("times,rows,held", [(1.0, None, None), (100, None, "times its usual week"), (1.0, 3, "times its usual week")],
                         ids=["a normal new week", "dollars in cents", "half a file"])
def test_a_new_week_must_look_like_the_others(tmp_path, put_back, times, rows, held):
    market(config.UPLOAD_DIR / "syndicated", "2026-12-19", times, rows)
    if held is None:
        pipeline.run()
        assert client.get("/api/overview").json()["latest_week"] == "2026-12-19"
    else:
        with pytest.raises(snapshots.Held, match=held):
            pipeline.run()


def test_a_missing_file_does_not_quietly_shorten_history(put_back):
    path = market(config.UPLOAD_DIR / "syndicated", "2026-12-19")
    pipeline.run()
    path.unlink()
    with pytest.raises(snapshots.Held, match="latest week would go back from 2026-12-19 to 2026-12-12"):
        pipeline.run()
    r = client.post("/api/pipeline/run")
    assert r.status_code == 422 and r.json()["approvable"]


# ------------------------------------------------------------------ versions
def test_a_request_reads_one_version_to_the_end():
    with db.pinned():
        before = db.model()
        pipeline.run()
        assert db.model() == before and db.live().stem != before.stem
        assert analytics.overview()["our_dollars_l52"]                  # still readable
    assert db.model().stem == db.live().stem


def test_only_the_last_few_are_kept_and_never_the_live_one_removed(monkeypatch):
    monkeypatch.setattr(snapshots, "KEEP", 2)
    first = db.live().stem
    pipeline.run()
    assert len(snapshots.listing()) == 2
    snapshots.use(first, "test", "test")
    monkeypatch.setattr(snapshots, "KEEP", 1)
    snapshots.publish(db.live())
    assert first in {v["id"] for v in snapshots.listing()} and config.DB_PATH.exists()
    assert client.post("/api/versions/use", json={"id": "nothing", "note": "x"}).status_code == 404


def test_the_planner_is_ready_before_a_version_goes_live(monkeypatch):
    monkeypatch.setenv("GL_WARM", "1")
    pipeline.run()
    assert db.live().with_suffix(".models.pkl").exists()
    client.get("/api/filters")                                          # any first request picks the models up
    monkeypatch.setattr(planner, "response_curves", lambda: pytest.fail("worked out again"))
    assert client.get("/api/plan").status_code == 200


def test_a_restart_rebuilds_only_for_new_code(monkeypatch):
    assert not pipeline.needed()
    monkeypatch.setattr(prebuild, "code_version", lambda: "newer code")
    assert pipeline.needed()


def test_a_model_from_before_versions_can_be_gone_back_to(tmp_path):
    shutil.copytree(config.RAW_DIR, tmp_path / "raw")
    shutil.copyfile(config.DB_PATH, tmp_path / "gl.duckdb")             # a plain file, as before 0.18
    env = {**os.environ, "GL_DATA_DIR": str(tmp_path), "GL_DB_PATH": str(tmp_path / "gl.duckdb"), "PYTHONPATH": str(config.ROOT)}
    subprocess.run([sys.executable, "-m", "growthlens.pipeline", "--approve", "test"], env=env, check=True, capture_output=True)
    r = subprocess.run([sys.executable, "-m", "growthlens.snapshots", "list"], env=env, check=True, capture_output=True, text=True)
    assert len(r.stdout.splitlines()) == 2 and (tmp_path / "gl.duckdb").is_symlink()


# ------------------------------------------------------------------ what people type in
def test_programs_saving_together_lose_nothing(tmp_path):
    add = "from growthlens import state\nfor _ in range(25):\n    with state.edit('n') as d: d['n'] = d.get('n', 0) + 1"
    env = {**os.environ, "GL_DATA_DIR": str(tmp_path), "PYTHONPATH": str(config.ROOT)}
    jobs = [subprocess.Popen([sys.executable, "-c", add], env=env) for _ in range(4)]
    assert [j.wait(60) for j in jobs] == [0] * 4
    r = subprocess.run([sys.executable, "-c", "from growthlens import state; print(state.get('n')['n'])"], env=env, capture_output=True, text=True)
    assert r.stdout.strip() == "100"


def test_a_failed_change_saves_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(state, "PATH", tmp_path / "state.db")
    with pytest.raises(RuntimeError), state.edit("x") as d:
        d["half"] = True
        raise RuntimeError
    assert state.get("x") == {}


def test_the_old_json_files_are_read_in_once(monkeypatch, tmp_path):
    monkeypatch.setattr(shared, "URL", "")                               # one server's files; tests/test_more_servers.py has the other case
    (tmp_path / "issue_register.json").write_text('{"k": {"status": "acknowledged", "owner": "Priya"}}')
    (tmp_path / "product_attributes.json").write_text('{"attributes": [{"name": "Mine", "upcs": []}]}')
    (tmp_path / "audit.jsonl").write_text('{"at": "2026-12-01T09:00:00", "action": "a", "actor": "x"}\n'
                                          '{"at": "2026-12-02T09:00:00", "action": "b", "actor": "x"}\n')
    monkeypatch.setattr(state, "PATH", tmp_path / "state.db")
    assert register.load()["k"]["owner"] == "Priya" and state.get("tags")["attributes"][0]["name"] == "Mine"
    assert [e["action"] for e in audit.recent()] == ["b", "a"]
    assert (tmp_path / "issue_register.json.imported").exists() and not (tmp_path / "issue_register.json").exists()


def test_an_acknowledged_issue_shows_at_once():
    issue = next(i for i in client.get("/api/quality").json()["issues"] if i["status"] != "acknowledged")
    client.post("/api/quality/ack", json={"issue_key": issue["issue_key"], "owner": "Sam"})
    now = next(i for i in client.get("/api/quality").json()["issues"] if i["issue_key"] == issue["issue_key"])
    assert now["status"] == "acknowledged" and now["owner"] == "Sam"


# ------------------------------------------------------------------ backup
@pytest.fixture
def accounts(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    auth.add_user("vera", "correct horse battery")
    yield
    auth.remove_user("vera")


def test_a_backup_rebuilds_to_the_same_numbers(tmp_path, monkeypatch, accounts):
    client.get("/api/attributes")
    monkeypatch.setenv("GL_BACKUP_DIR", str(tmp_path / "b"))
    out = backup.run()
    assert out["problem"] is None and not out["accounts"]               # accounts only go into an encrypted file
    assert os.stat(out["file"]).st_mode & 0o077 == 0
    m = backup.restore(out["file"], tmp_path / "new")
    assert m["headline"]["tags"] >= 1 and (tmp_path / "new" / "state.db").exists() and "users.json" not in m["files"]
    with pytest.raises(ValueError, match="isn't empty"):
        backup.restore(out["file"], tmp_path / "new")


def test_an_encrypted_backup_opens_only_with_its_password(tmp_path, monkeypatch, accounts):
    monkeypatch.setenv("GL_BACKUP_PASSWORD", "a long enough password")
    out = backup.make(tmp_path / "b")
    assert out["encrypted"] and out["accounts"]
    body = open(out["file"], "rb").read()
    assert body.startswith(backup.MAGIC) and b"\x1f\x8b\x08" not in body[len(backup.MAGIC) + 16:]     # no readable archive inside
    assert "users.json" in backup.restore(out["file"], tmp_path / "ok")["files"]
    monkeypatch.setenv("GL_BACKUP_PASSWORD", "another password")
    assert "Wrong GL_BACKUP_PASSWORD" in backup.check(out["file"])


def loaf_csv(path, day, units):
    path.write_text("Date,Product,Brand,Store,Units\n" + "".join(f"{day},Loaf {i},Acme,Shop A,{units}\n" for i in range(5)))
    return anydata.Source([path])


@pytest.fixture
def dataset(tmp_path):
    src = loaf_csv(tmp_path / "first.csv", "2026-01-03", 10)
    columns = {"date": "Date", "product": "Product", "brand": "Brand", "store": "Store", "units": "Units"}
    meta = anydata.load(src, "Backed up", columns, {})
    anydata.add_more(meta["id"], loaf_csv(tmp_path / "second.csv", "2026-01-10", 20), "add")
    anydata.choose_brands(meta["id"], ["Acme"])
    yield meta["id"]
    shutil.rmtree(anydata.root() / meta["id"], ignore_errors=True)


def test_datasets_come_back_from_a_backup(tmp_path, monkeypatch, dataset):
    (anydata.root() / ".tmp-half").mkdir()                              # somebody is loading another one
    (anydata.root() / ".tmp-half" / "meta.json").write_text("{")
    try:
        out = backup.run(str(tmp_path / "b"))
    finally:
        shutil.rmtree(anydata.root() / ".tmp-half")
    assert out["problem"] is None and out["datasets"] == len(anydata.saved())
    live = anyview.view(dataset)
    files = backup.restore(out["file"], tmp_path / "new")["files"]
    assert not [n for n in files if "/." in n]
    monkeypatch.setattr(anydata, "root", lambda: tmp_path / "new" / "datasets")
    anyview._view.cache_clear()
    assert anyview.view(dataset) == live and live["totals"]["units"]["value"] == 150
    assert anydata.meta_of(dataset)["ours"] == ["Acme"]
    assert anydata.undo_more(dataset)["used"] == 5                      # the files behind it came back too
    anyview._view.cache_clear()


def test_a_dataset_that_does_not_come_back_whole_is_noticed(tmp_path, dataset):
    folder = anydata.root() / dataset
    meta = json.loads((folder / "meta.json").read_text())
    (folder / "meta.json").write_text(json.dumps(meta | {"used": 99}))
    assert "Backed up would have 10 rows after a restore, not 99" in backup.check(backup.make(tmp_path / "b")["file"])
    (folder / "meta.json").write_text(json.dumps(meta))
    (folder / "lines-2.parquet").unlink()
    assert "Backed up doesn't open" in backup.check(backup.make(tmp_path / "b2")["file"])


def test_a_dataset_that_changes_during_the_backup_is_read_again(tmp_path, monkeypatch, dataset):
    folder, real, reads = anydata.root() / dataset, Path.read_bytes, []

    def changing(path):
        body = real(path)
        if path.parent == folder and not reads:                         # a file is added just after the first one is read
            reads.append(path)
            anydata.add_more(dataset, loaf_csv(tmp_path / "third.csv", "2026-01-17", 30), "add")
        return body
    monkeypatch.setattr(Path, "read_bytes", changing)
    monkeypatch.setattr(backup.time, "sleep", lambda s: None)
    got = backup._dataset(folder)
    assert json.loads(got[f"datasets/{dataset}/meta.json"])["used"] == 15 and f"datasets/{dataset}/lines-3.parquet" in got
    assert got[f"datasets/{dataset}/facts.parquet"] == real(folder / "facts.parquet")
    monkeypatch.setattr(Path, "read_bytes", lambda p: (_ for _ in ()).throw(FileNotFoundError()))
    with pytest.raises(ValueError, match="kept changing"):
        backup._dataset(folder)
    anydata.remove(dataset)
    assert backup._dataset(folder) == {}


def test_the_restore_test_ignores_what_a_slow_query_prints(tmp_path, monkeypatch, dataset):
    """DuckDB draws a progress bar on standard output once a query takes over two seconds, after the program's own lines."""
    (tmp_path / "sitecustomize.py").write_text("import atexit\natexit.register(print, '100% ▕████▏ (<1 second remaining)')\n", encoding="utf-8")
    out = backup.make(tmp_path / "b")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("PYTHONUTF8", "1")
    assert backup.check(out["file"]) is None


def test_a_bad_backup_is_noticed(tmp_path, monkeypatch):
    out = backup.make(tmp_path / "b")
    whole = open(out["file"], "rb").read()
    (tmp_path / "cut.tar.gz").write_bytes(whole[:len(whole) // 2])
    assert "can't be read" in backup.check(tmp_path / "cut.tar.gz")
    real = backup._headline
    monkeypatch.setattr(backup, "_headline", lambda: {**real(), "dollars_l52": 1})     # the files no longer make the live numbers
    assert "dollars_l52 would differ" in backup.check(backup.make(tmp_path / "b2")["file"])
    with pytest.raises(ValueError, match="outside the data folder"):
        backup.make(config.DATA_DIR / "backups")


# ------------------------------------------------------------------ noticing that something didn't happen
MONDAY = datetime(2026, 12, 28)


@pytest.fixture
def quiet(monkeypatch, tmp_path):
    """Everything fine at 09:00 on Monday 28 December 2026."""
    monkeypatch.setattr(config, "REPORT_DIR", tmp_path / "reports")
    monkeypatch.setattr(state, "PATH", tmp_path / "state.db")
    monkeypatch.setenv("GL_BACKUP_DIR", str(tmp_path / "b"))
    (tmp_path / "reports").mkdir()

    def set_(report=MONDAY + timedelta(hours=7), backed=MONDAY + timedelta(hours=1), load="published", problem=None):
        (tmp_path / "reports" / "latest.json").write_text(json.dumps({"generated_at": report.isoformat()}))
        for name, doc in (("last_load", {"at": "2026-12-28T07:00:00", "result": load, "seconds": 20}),
                          ("last_backup", {"at": backed.isoformat(), "problem": problem})):
            with state.edit(name) as d:
                d.update(doc)
    set_()
    return set_


def test_watch_is_quiet_when_all_is_well(quiet):
    assert watch.problems(MONDAY + timedelta(hours=9)) == []


@pytest.mark.parametrize("change,hour,said", [
    ({"report": MONDAY - timedelta(days=7)}, 9, "report for Monday 2026-12-28 hasn't been built"),
    ({"report": MONDAY - timedelta(days=7)}, 7, None),                  # not due until 08:00
    ({"load": "held"}, 9, "was held"),
    ({"backed": MONDAY - timedelta(days=2)}, 9, "No backup since"),
    ({"problem": "x"}, 9, "restore test"),
])
def test_watch_says_what_is_wrong(quiet, change, hour, said):
    quiet(**change)
    found = watch.problems(MONDAY + timedelta(hours=hour))
    assert (len(found) == 1 and said in found[0]) if said else found == []


def test_the_alert_is_posted_and_the_exit_code_says_so(quiet, monkeypatch, capsys):
    import httpx
    sent = []
    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: (sent.append((url, json)), httpx.Response(200, request=httpx.Request("POST", url)))[1])
    monkeypatch.setenv("GL_ALERT_WEBHOOK", "https://hooks.example.com/secret")
    quiet(load="failed")
    with pytest.raises(SystemExit) as e:
        watch.main()
    assert e.value.code == 1 and "was failed" in sent[0][1]["text"] and "secret" not in capsys.readouterr().out


def test_ready_answers_a_monitor(monkeypatch, tmp_path):
    monkeypatch.setenv("GL_AUTH", "accounts")
    monkeypatch.setenv("GL_SESSION_SECRET", "x" * 40)
    r = client.get("/api/ready")                                        # no sign-in: a monitor has none
    assert r.status_code == 200 and r.json()["snapshot"] == db.live().stem and "files" not in r.text
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "none.duckdb")
    assert client.get("/api/ready").status_code == 503


def test_a_page_does_not_wait_minutes_for_the_weather(monkeypatch):
    import urllib.error

    from growthlens import weather
    waited = []
    monkeypatch.setattr(weather, "_FORECAST_CACHE", {})
    monkeypatch.setattr(weather.time, "sleep", waited.append)
    monkeypatch.setattr(weather.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError("blocked")))
    assert not weather.forecast()["available"] and sum(waited) <= 5
