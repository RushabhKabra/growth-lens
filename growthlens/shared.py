"""More than one API server (phase 5 of docs/SYSTEM_DESIGN.md, set up in docs/MORE_SERVERS.md).

Set GL_STATE_URL to a Postgres database and what growthlens/state.py keeps goes there instead of into data/state.db, so
every server sees the same tags, issues, accounts and running load. The data folder must then be one that all servers
share, under the same path. Postgres also holds the lock for rebuilds, because file locks can't be relied on across
machines, and the name of the live version. Without GL_STATE_URL none of this is used.

Each server keeps its own copy of the versions it reads, in GL_LOCAL_DIR: DuckDB is quick on a local disk, and doesn't
need the shared one to handle its locks.

One database per deployment. The connection must be a direct one: a pooler that hands connections round between
transactions (PgBouncer in transaction mode) would lose the lock.
"""
from __future__ import annotations

import atexit
import functools
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import config

URL = os.getenv("GL_STATE_URL", "").strip()
WAIT = 5                               # seconds to wait for a connection before saying it can't be reached
PRIVATE = ("accounts", "live")         # not in a backup's state.db: password hashes, and a version it doesn't hold
_LOAD_LOCK = 4715001                   # the numbers are arbitrary, but every server must use the same ones
_DOC_LOCK = 4715002


class Unavailable(RuntimeError):
    def __init__(self):
        super().__init__("The database that the servers share can't be reached. Try again in a minute")


def on() -> bool:
    return bool(URL)


@contextmanager
def _told_plainly():
    """The driver's own message can name the host and user, so it doesn't reach a page."""
    import psycopg
    try:
        yield
    except (psycopg.OperationalError, psycopg.InterfaceError) as e:
        raise Unavailable from e


_OPENING = threading.Lock()


@functools.cache
def _pool(url: str):
    from psycopg_pool import ConnectionPool
    pool = ConnectionPool(url, min_size=1, max_size=10, timeout=WAIT, check=ConnectionPool.check_connection,
                          kwargs={"connect_timeout": WAIT}, open=True)
    atexit.register(pool.close)
    return pool


_CREATED: set[str] = set()


@contextmanager
def _connection():
    """One transaction."""
    with _OPENING:
        pool = _pool(URL)
    with _told_plainly(), pool.connection() as con:
        if URL not in _CREATED:
            _create(con)
            con.commit()
            _CREATED.add(URL)
        yield con


def _create(con) -> None:
    con.execute("SELECT pg_advisory_xact_lock(%s, 0)", (_DOC_LOCK,))          # another server may be starting too
    if con.execute("SELECT to_regclass('docs')").fetchone()[0]:
        return
    con.execute("CREATE TABLE docs (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
    con.execute("CREATE TABLE log (id BIGSERIAL PRIMARY KEY, at TEXT NOT NULL, body TEXT NOT NULL)")
    con.execute("CREATE TABLE failed_sign_ins (key TEXT NOT NULL, at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp())")
    con.execute("CREATE INDEX ON failed_sign_ins (key, at)")
    _import(con)


def _import(con) -> None:
    """The first start with an empty database: bring over what one server kept in files. They are renamed, not deleted."""
    from . import state
    done = []
    if state.PATH.exists() or any((state.PATH.parent / f).exists() for f in (*state.OLD_FILES.values(), state.OLD_LOG)):
        with state.local() as old:
            docs = [d for d in old.execute("SELECT name, body FROM docs") if d[0] not in PRIVATE]
            entries = old.execute("SELECT at, body FROM log ORDER BY id").fetchall()
        with con.cursor() as cur:
            cur.executemany("INSERT INTO docs VALUES (%s, %s)", docs)
            cur.executemany("INSERT INTO log (at, body) VALUES (%s, %s)", entries)
        done.append(state.PATH)
    users = Path(os.getenv("GL_USERS_FILE") or config.DATA_DIR / "users.json")
    if users.exists():
        con.execute("INSERT INTO docs VALUES ('accounts', %s)", (json.dumps(json.loads(users.read_text())),))
        done.append(users)
    con.commit()
    for p in done:
        p.rename(p.with_name(p.name + ".imported"))


# ------------------------------------------------------------------ what growthlens/state.py needs
def get(name: str) -> dict:
    with _connection() as con:
        row = con.execute("SELECT body FROM docs WHERE name = %s", (name,)).fetchone()
    return json.loads(row[0]) if row else {}


_SAVE = "INSERT INTO docs VALUES (%s, %s) ON CONFLICT (name) DO UPDATE SET body = excluded.body"


@contextmanager
def edit(name: str):
    with _connection() as con:
        # not SELECT ... FOR UPDATE: the document may not be there yet, and then there is nothing to lock
        con.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (_DOC_LOCK, name))
        row = con.execute("SELECT body FROM docs WHERE name = %s", (name,)).fetchone()
        before = row[0] if row else "{}"
        doc = json.loads(before)
        yield doc
        after = json.dumps(doc, default=str)
        if after != before:
            con.execute(_SAVE, (name, after))


def log(at: str, body: str) -> None:
    with _connection() as con:
        con.execute("INSERT INTO log (at, body) VALUES (%s, %s)", (at, body))


def recent(limit: int) -> list[dict]:
    with _connection() as con:
        return [json.loads(b) for (b,) in con.execute("SELECT body FROM log ORDER BY id DESC LIMIT %s", (limit,))]


def clock() -> float:
    """The database's time: the servers' own clocks may differ."""
    with _connection() as con:
        return float(con.execute("SELECT extract(epoch FROM clock_timestamp())").fetchone()[0])


def copy_to(path) -> None:
    """As a state.db, so a backup made here restores on one server too."""
    with _connection() as con:
        docs = [d for d in con.execute("SELECT name, body FROM docs") if d[0] not in PRIVATE]
        entries = con.execute("SELECT at, body FROM log ORDER BY id").fetchall()
    dst = sqlite3.connect(path)
    try:
        dst.execute("CREATE TABLE docs (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
        dst.execute("CREATE TABLE log (id INTEGER PRIMARY KEY, at TEXT NOT NULL, body TEXT NOT NULL)")
        dst.executemany("INSERT INTO docs VALUES (?, ?)", docs)
        dst.executemany("INSERT INTO log (at, body) VALUES (?, ?)", entries)
        dst.commit()
    finally:
        dst.close()


# ------------------------------------------------------------------ failed sign-ins, counted across the servers
def failed(keys: list[str], window: int) -> dict[str, int]:
    with _connection() as con:
        return dict(con.execute("SELECT key, count(*) FROM failed_sign_ins WHERE key = ANY(%s) "
                                "AND at > clock_timestamp() - make_interval(secs => %s) GROUP BY key", (keys, window)).fetchall())


def add_failed(keys: list[str], window: int) -> None:
    with _connection() as con:
        con.execute("DELETE FROM failed_sign_ins WHERE at < clock_timestamp() - make_interval(secs => %s)", (window,))
        con.execute("INSERT INTO failed_sign_ins (key) SELECT unnest(%s::text[])", (keys,))


def forget_failed(key: str) -> None:
    with _connection() as con:
        con.execute("DELETE FROM failed_sign_ins WHERE key = %s", (key,))


# ------------------------------------------------------------------ one rebuild at a time, on any server
_HOLDING = None                        # the connection that has the lock; the lock goes when it does


@contextmanager
def exclusive(wait: bool = True):
    """Gives False if somebody else has it and wait is off. Postgres frees it when the holder's connection ends, so a
    server that dies can't leave it stuck."""
    global _HOLDING
    import psycopg
    with _told_plainly():
        con = psycopg.connect(URL, autocommit=True, connect_timeout=WAIT)
    try:
        with _told_plainly():
            for name, value in (("idle", 30), ("interval", 10), ("count", 3)):      # notice a server that lost its network
                con.execute(f"SET tcp_keepalives_{name} = {value}")
            if wait:
                con.execute("SELECT pg_advisory_lock(%s)", (_LOAD_LOCK,))
            elif not con.execute("SELECT pg_try_advisory_lock(%s)", (_LOAD_LOCK,)).fetchone()[0]:
                con.close()
        if con.closed:
            yield False
            return
        _HOLDING = con
        try:
            yield True
        finally:
            _HOLDING = None
    finally:
        con.close()


def still_mine() -> bool:
    """False when the connection was lost during a long build, because another server may have the lock by now."""
    import psycopg
    if _HOLDING is None:
        return True
    try:
        _HOLDING.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


# ------------------------------------------------------------------ the live version
def live_name() -> str | None:
    return get("live").get("id")


def set_live(name: str) -> None:
    """Sent over the connection that holds the lock, so a server that has lost it can't make its version live."""
    if _HOLDING is None:
        with edit("live") as doc:
            doc["id"] = name
        return
    with _told_plainly():
        _HOLDING.execute(_SAVE, ("live", json.dumps({"id": name})))


def local_copy(p: Path) -> Path:
    """This server's own copy of a version. Versions never change, so it is copied once."""
    base = os.getenv("GL_LOCAL_DIR")
    here = (Path(base).expanduser() if base else Path.home() / ".cache" / "growth-lens") / hashlib.sha256(str(p.parent).encode()).hexdigest()[:12]
    mine = here / p.name
    if mine.exists():
        return mine
    with _OPENING:
        if mine.exists():
            return mine
        here.mkdir(parents=True, exist_ok=True, mode=0o700)
        for old in here.glob("*.duckdb"):                  # versions that are no longer kept
            if not (p.parent / old.name).exists():
                old.unlink(missing_ok=True)
                old.with_suffix(".models.pkl").unlink(missing_ok=True)
        for src in (p.with_suffix(".models.pkl"), p):      # the model last: once it is here, all of it is
            if src.exists():
                tmp = here / f".{uuid.uuid4().hex}"
                try:
                    shutil.copy2(src, tmp)                 # with its time, which names it in the caches
                    os.replace(tmp, here / src.name)
                finally:
                    tmp.unlink(missing_ok=True)
    return mine
