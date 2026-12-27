"""Phase 5 of docs/SYSTEM_DESIGN.md: several API servers on one data folder and one Postgres (growthlens/shared.py)."""
import hashlib
import hmac
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from pg import new_database, server
from test_versions import market

from api import main
from growthlens import audit, auth, backup, config, db, pipeline, shared, snapshots, state, watch


@pytest.fixture(scope="module")
def postgres():
    with server() as url:
        yield url


@pytest.fixture
def on(postgres, monkeypatch, tmp_path):
    """This program as one of several servers, with an empty database and nothing in files to bring over."""
    url = new_database(postgres)
    monkeypatch.setattr(shared, "URL", url)
    monkeypatch.setattr(state, "PATH", tmp_path / "none" / "state.db")
    monkeypatch.setenv("GL_LOCAL_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("GL_USERS_FILE", str(tmp_path / "none" / "users.json"))
    yield url
    shared._pool(url).close()


# ------------------------------------------------------------------ state
def test_nobodys_change_is_lost(on):
    def add(i):
        with state.edit("tags") as doc:                    # the document doesn't exist yet, so there is no row to lock
            seen = doc.get("n", [])
            time.sleep(0.005)
            doc["n"] = seen + [i]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(add, range(40)))
    assert sorted(state.get("tags")["n"]) == list(range(40))
    with pytest.raises(ZeroDivisionError), state.edit("tags") as doc:
        doc["n"] = []
        1 / 0
    assert len(state.get("tags")["n"]) == 40               # all of a change, or none of it


def test_the_log_is_newest_first(on):
    for i in range(3):
        audit.log("did", "vera", n=i)
    assert [e["n"] for e in audit.recent(2)] == [2, 1]


def test_what_one_server_kept_is_brought_over_once(postgres, monkeypatch, tmp_path):
    monkeypatch.setattr(state, "PATH", tmp_path / "state.db")
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    monkeypatch.setenv("GL_USERS_FILE", str(tmp_path / "users.json"))
    with state.edit("tags") as doc:
        doc["attributes"] = ["Keep me"]
    audit.log("did", "vera")
    auth.add_user("vera", "a password", "analyst")
    url = new_database(postgres)
    monkeypatch.setattr(shared, "URL", url)
    with ThreadPoolExecutor(4) as pool:                    # several servers starting together
        assert all(d == {"attributes": ["Keep me"]} for d in pool.map(lambda _: state.get("tags"), range(8)))
    assert len(audit.recent(9)) == 1 and auth.check_password("vera", "a password")["role"] == "analyst"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.db.imported", "users.json.imported"]
    shared._pool(url).close()


def test_accounts_and_lockouts_count_on_every_server(on):
    auth.add_user("vera", "a password")
    for _ in range(auth.MAX_FAILS):
        assert auth.check_password("vera", "wrong", "10.0.0.1")["reason"] == "wrong"
    auth._FAILS.clear()                                    # another server's memory knows nothing of it
    assert auth.check_password("vera", "a password", "10.0.0.1")["reason"] == "locked"
    assert auth.check_password("vera", "a password", "10.0.0.2")["ok"]
    with psycopg.connect(on) as con:
        con.execute("UPDATE failed_sign_ins SET at = at - interval '16 minutes'")
    assert auth.check_password("vera", "a password", "10.0.0.1")["ok"]


# ------------------------------------------------------------------ the lock
def test_one_rebuild_at_a_time_across_servers(on):
    order = []
    with shared.exclusive() as mine:                       # as another server would take it
        assert mine
        with snapshots.one_at_a_time(wait=False) as other:
            assert not other
        def second():
            with shared.exclusive() as yes:
                order.append(yes)
        t = threading.Thread(target=second)
        t.start()
        time.sleep(0.3)
        assert order == []
    t.join(5)
    assert order == [True]


def test_a_server_that_lost_the_lock_cant_publish(on):
    with shared.exclusive():
        assert shared.still_mine()
        with psycopg.connect(on, autocommit=True) as con:
            con.execute("SELECT pg_terminate_backend(%s)", (shared._HOLDING.info.backend_pid,))
        with pytest.raises(shared.Unavailable):
            shared.set_live("mine")
        assert not shared.still_mine()
        with shared.exclusive(wait=False) as other:        # free again, although the first hasn't noticed
            assert other
    assert shared.live_name() is None


def test_a_load_that_lost_the_lock_changes_nothing(on, monkeypatch):
    live, kept = db.live(), sorted(p.name for p in snapshots.folder().iterdir())
    def cut(_model):
        with psycopg.connect(on, autocommit=True) as con:
            con.execute("SELECT pg_terminate_backend(%s)", (shared._HOLDING.info.backend_pid,))
    monkeypatch.setattr(pipeline.prebuild, "ahead", cut)
    with pytest.raises(RuntimeError, match="lost during the load"):
        pipeline.run()
    assert db.live() == live and sorted(p.name for p in snapshots.folder().iterdir()) == kept


# ------------------------------------------------------------------ the live version
def test_each_server_reads_its_own_copy(on, tmp_path):
    snapshots.publish(db.live())
    mine = db.model()
    assert mine.is_relative_to(tmp_path / "local") and mine.read_bytes() == db.live().read_bytes()
    assert mine.stat().st_mtime == db.live().stat().st_mtime and mine.parent.stat().st_mode & 0o077 == 0
    gone = mine.with_name("20200101-000000-000.duckdb")
    gone.write_bytes(b"x")
    mine.unlink()
    assert db.model().exists() and not gone.exists()       # a version nobody keeps any more is tidied away


def test_the_database_says_which_version_is_live_not_the_link(on):
    now = db.live()
    old = snapshots.folder() / "20200101-000000-000.duckdb"
    shutil.copy2(now, old)
    try:
        shared.set_live(old.stem)
        assert db.live() == old
        shared.set_live("one that isn't here")             # a restored folder with an older database
        assert db.live() == now
    finally:
        old.unlink()


def test_the_second_server_to_start_doesnt_build_again(on, monkeypatch):
    monkeypatch.setattr(pipeline, "needed", lambda: False)
    live = db.live()
    assert pipeline.run(if_needed=True) is None and db.live() == live


def test_pages_stay_up_when_postgres_is_down(on, monkeypatch):
    monkeypatch.setattr(shared, "WAIT", 1)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(shared, "URL", f"postgresql://gl:hush@127.0.0.1:{s.getsockname()[1]}/x")
        client = TestClient(main.app)
        assert client.get("/api/overview").status_code == 200                # numbers, from the link
        r = client.get("/api/audit")
        assert r.status_code == 503 and "can't be reached" in r.json()["detail"] and "hush" not in r.text
        r = client.get("/api/ready")
        assert r.status_code == 503 and "hush" not in r.text
        monkeypatch.setenv("GL_AUTH", "accounts")
        monkeypatch.setenv("GL_SESSION_SECRET", "x" * 40)
        raw = json.dumps({"u": "vera", "exp": time.time() + 99, "s": 1}).encode()
        good = f"{auth._b64(raw)}.{auth._b64(hmac.new(b'x' * 40, raw, hashlib.sha256).digest())}"
        r = TestClient(main.app, cookies={auth.COOKIE: good}).get("/api/overview")
        assert r.status_code == 503 and "our_dollars" not in r.text          # who may look can't be checked, so nobody gets in
        shared._pool(shared.URL).close()


# ------------------------------------------------------------------ backups
def test_a_backup_restores_on_one_server(on, tmp_path, monkeypatch):
    auth.add_user("vera", "a password")
    with state.edit("tags") as doc:
        doc["attributes"] = [{"name": "Keep me"}]
    snapshots.publish(db.live())
    plain = backup.make(tmp_path / "plain")
    assert not plain["accounts"]
    backup.restore(plain["file"], tmp_path / "one")
    con = sqlite3.connect(tmp_path / "one" / "state.db")
    names = {n for (n,) in con.execute("SELECT name FROM docs")}
    assert "tags" in names and not names & {"accounts", "live"}              # no password hashes without encryption
    con.close()
    monkeypatch.setenv("GL_BACKUP_PASSWORD", "a long password")
    full = backup.run(str(tmp_path / "full"))
    assert full["accounts"] and full["problem"] is None, full
    assert state.get("tags")["attributes"] and watch.ready()["ready"]        # the restore test left the live state alone


# ------------------------------------------------------------------ two real servers
@pytest.fixture(scope="module")
def two(postgres, tmp_path_factory):
    """Two API programs with one data folder and one database, each with its own local disk."""
    tmp = tmp_path_factory.mktemp("two")
    data, url = tmp / "data", new_database(postgres)
    data.mkdir()
    for name in ("raw", "reference"):
        if (config.DATA_DIR / name).exists():
            shutil.copytree(config.DATA_DIR / name, data / name)
    env = {k: v for k, v in os.environ.items() if k not in ("GL_DB_PATH",)}
    env |= {"GL_DATA_DIR": str(data), "GL_STATE_URL": url, "GL_WARM": "0", "PYTHONWARNINGS": "ignore", "GL_AUTH": "accounts",
            "GL_SESSION_SECRET": "s" * 40}
    subprocess.run([sys.executable, "-m", "growthlens.auth", "add", "ana", "--role", "admin", "--password-stdin"], input="a password",
                   text=True, env=env, cwd=config.ROOT, check=True, capture_output=True)
    procs, at = [], []
    for n in ("a", "b"):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        log = (tmp / f"{n}.log").open("w")
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "api.main:app", "--port", str(port)], cwd=config.ROOT, stdout=log,
                                      stderr=log, env={**env, "GL_LOCAL_DIR": str(tmp / n)}))
        at.append(httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60))
    try:
        for i, c in enumerate(at):                         # both start on an empty folder, so one builds and one waits
            end = time.time() + 90
            while True:
                try:
                    c.get("/api/health")
                    break
                except httpx.TransportError:
                    assert procs[i].poll() is None and time.time() < end, (tmp / f"{'ab'[i]}.log").read_text()
                    time.sleep(0.2)
        yield SimpleNamespace(a=at[0], b=at[1], data=data, procs=procs, tmp=tmp)
    finally:
        for c in at:
            c.close()
        for p in procs:
            p.terminate()
            p.wait(20)


def finished(c):
    for _ in range(600):
        now = c.get("/api/loads/current").json()
        if now["status"] != "running":
            return now
        time.sleep(0.1)
    raise AssertionError(now)


def overview(c):
    """Rounded: DuckDB adds up in parallel, so the last digits can differ from one time to the next."""
    return {k: round(v, 6) if isinstance(v, float) else v for k, v in c.get("/api/overview").json().items() if not isinstance(v, (list, dict))}


def upload(c, path):
    with path.open("rb") as fh:
        p = c.post("/api/hub/preview", files={"file": (path.name, fh, "text/csv")}).json()
    return {"upload_id": p["upload_id"], "filename": path.name, "source_type": p["proposal"]["source_type"], "background": True,
            "mapping": {f: m["column"] for f, m in p["proposal"]["mapping"].items()}}


def test_two_servers_act_as_one(two, tmp_path):
    a, b = two.a, two.b
    assert len(list((two.data / "snapshots").glob("*.duckdb"))) == 1         # built once, though both started at once
    assert a.get("/api/overview").status_code == 401
    assert a.post("/api/auth/login", json={"username": "ana", "password": "a password"}).status_code == 200
    b.cookies.update(a.cookies)                            # signed in on one is signed in on the other
    assert overview(a) == overview(b)

    assert a.post("/api/attributes/create", json={"name": "Shared tag", "description": ""}).status_code == 200
    assert "Shared tag" in b.get("/api/attributes").text

    # a dataset of its own: looked at on one, loaded by the other, seen on both, and gone from both once removed
    csv = "date,product,units\n" + "".join(f"2026-{m:02d}-01,Bread,{m}\n" for m in range(1, 13))
    seen = a.post("/api/datasets/look", files={"file": ("mine.csv", csv.encode(), "text/csv")}).json()
    r = b.post("/api/datasets/add", json={"upload_id": seen["upload_id"], "filename": "mine.csv", "name": "Mine",
                                          "mapping": {"date": "date", "product": "product", "units": "units"}})
    assert r.status_code == 200, r.text
    which = {"id": r.json()["id"]}
    assert all(c.get("/api/datasets/view", params=which).status_code == 200 for c in (a, b))
    assert b.post("/api/datasets/remove", json=which).status_code == 200
    assert [c.get("/api/datasets/view", params=which).status_code for c in (a, b)] == [404, 404]

    load = upload(a, market(tmp_path, "2026-12-19"))       # previewed on one, loaded by the other, watched on both
    assert b.post("/api/hub/commit", json=load).status_code == 202
    assert a.get("/api/loads/current").json()["status"] == "running"
    assert a.post("/api/pipeline/run", json={"background": True}).status_code == 423
    end = finished(a)
    assert end["status"] == "done", end
    for c in (a, b):                                       # the very next page on either has the new week
        assert c.get("/api/overview").json()["latest_week"] == "2026-12-19"
    assert a.get("/api/ready").json()["snapshot"] == b.get("/api/ready").json()["snapshot"]

    first = min(v["id"] for v in a.get("/api/versions").json())
    assert b.post("/api/versions/use", json={"id": first, "note": "test"}).status_code == 200
    assert a.get("/api/overview").json()["latest_week"] == "2026-12-12"


def test_one_server_dies_during_a_load(two, tmp_path):
    """Its load dies with it, as when a machine is lost. The other carries on and tidies up."""
    a, b = two.a, two.b
    a.post("/api/auth/login", json={"username": "ana", "password": "a password"})
    b.cookies.update(a.cookies)
    was, files = overview(b), set((two.data / "uploads").glob("*/*"))
    load = upload(a, market(tmp_path, "2026-12-26"))
    assert a.post("/api/hub/commit", json=load).status_code == 202
    while not b.get("/api/loads/current").json()["step"]:
        time.sleep(0.02)
    two.procs[0].kill()
    mine = subprocess.run(["pgrep", "-f", f"growthlens.loads {b.get('/api/loads/current').json()['id']}"], capture_output=True, text=True).stdout.split()
    assert mine
    for pid in mine:
        os.kill(int(pid), signal.SIGKILL)
    assert overview(b) == was            # pages go on meanwhile
    end = finished(b)
    assert end["status"] == "failed" and "stopped before it finished" in end["error"]
    assert set((two.data / "uploads").glob("*/*")) == files and overview(b) == was
    assert b.post("/api/hub/commit", json=load).status_code == 202 and finished(b)["status"] == "done"
