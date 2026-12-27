"""What people type in and what the app remembers: issues, alerts, tags, the activity log, the last load and backup.

One SQLite file, data/state.db, beside the model but never part of it, so a rebuild or a rollback can't wipe it.
Each kind of state is one JSON document, changed inside a transaction. The app, `make weekly` and the MCP server are
separate programs; without the transaction, two of them saving together lost one person's change.

With GL_STATE_URL set they are in Postgres instead, for more than one API server (growthlens/shared.py).

Versions before 0.18 kept these in JSON files. They are read in once, then renamed to *.imported.
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime

from . import config, shared

PATH = config.DATA_DIR / "state.db"
OLD_FILES = {"issues": "issue_register.json", "alerts": "alert_register.json", "tags": "product_attributes.json"}
OLD_LOG = "audit.jsonl"


@contextmanager
def _open(write: bool = False):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(PATH, timeout=30, isolation_level=None)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'docs'").fetchone():
            _create(con)
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield con
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


def _create(con) -> None:
    con.execute("BEGIN IMMEDIATE")
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'docs'").fetchone():      # another program was first
            con.execute("COMMIT")
            return
        con.execute("CREATE TABLE docs (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
        con.execute("CREATE TABLE log (id INTEGER PRIMARY KEY, at TEXT NOT NULL, body TEXT NOT NULL)")
        done = []
        for name, file in OLD_FILES.items():
            if (p := PATH.parent / file).exists():
                con.execute("INSERT INTO docs VALUES (?, ?)", (name, json.dumps(json.loads(p.read_text()))))
                done.append(p)
        if (p := PATH.parent / OLD_LOG).exists():
            entries = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
            con.executemany("INSERT INTO log (at, body) VALUES (?, ?)", [(e.get("at", ""), json.dumps(e)) for e in entries])
            done.append(p)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    for p in done:
        p.rename(p.with_name(p.name + ".imported"))


def local():
    """The SQLite file itself, for bringing it over to Postgres."""
    return _open()


def get(name: str) -> dict:
    if shared.on():
        return shared.get(name)
    with _open() as con:
        row = con.execute("SELECT body FROM docs WHERE name = ?", (name,)).fetchone()
    return json.loads(row[0]) if row else {}


@contextmanager
def edit(name: str):
    """`with state.edit("tags") as doc:` change doc in place. Saved at the end, or not at all if something fails.
    Other programs wait their turn, so nobody's change is lost."""
    if shared.on():
        with shared.edit(name) as doc:
            yield doc
        return
    with _open(write=True) as con:
        row = con.execute("SELECT body FROM docs WHERE name = ?", (name,)).fetchone()
        before = row[0] if row else "{}"
        doc = json.loads(before)
        yield doc
        after = json.dumps(doc, default=str)
        if after != before:
            con.execute("INSERT INTO docs VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET body = excluded.body", (name, after))


def log(entry: dict) -> None:
    if shared.on():
        return shared.log(entry["at"], json.dumps(entry, default=str))
    with _open(write=True) as con:
        con.execute("INSERT INTO log (at, body) VALUES (?, ?)", (entry["at"], json.dumps(entry, default=str)))


def recent(limit: int) -> list[dict]:
    if shared.on():
        return shared.recent(limit)
    with _open() as con:
        return [json.loads(b) for (b,) in con.execute("SELECT body FROM log ORDER BY id DESC LIMIT ?", (limit,))]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def clock() -> float:
    """Seconds, on a clock that everything using this state agrees on."""
    return shared.clock() if shared.on() else time.time()


def copy_to(path) -> None:
    """A consistent copy, even while the app is writing."""
    if shared.on():
        return shared.copy_to(path)
    with _open():
        pass                                               # makes sure there is a file to copy
    src, dst = sqlite3.connect(PATH), sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
