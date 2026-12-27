"""DuckDB connection helpers and the named-SQL loader (all analytics SQL lives in /sql)."""
from __future__ import annotations

import functools
import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

import duckdb
import pandas as pd

from . import config, shared


def limit(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    """Keep DuckDB inside a small server's memory: GL_DB_MEMORY_MB and GL_DB_THREADS. Unset, it decides itself."""
    if mb := os.getenv("GL_DB_MEMORY_MB"):
        con.execute(f"SET memory_limit = '{int(mb)}MB'")
    if n := os.getenv("GL_DB_THREADS"):
        con.execute(f"SET threads = {int(n)}")
    return con


_PINNED: ContextVar[Path | None] = ContextVar("pinned_model", default=None)


def live() -> Path:
    """The model everyone sees now. DB_PATH is a link to it (growthlens/snapshots.py)."""
    if not config.DB_PATH.is_symlink():
        return config.DB_PATH
    if shared.on():                                        # a link in a shared folder can look old for a while
        try:
            if (name := shared.live_name()) and (p := config.DB_PATH.parent / "snapshots" / f"{name}.duckdb").exists():
                return p
        except shared.Unavailable:                         # the link is good enough until it is back
            pass
    return config.DB_PATH.resolve()


def current() -> Path | None:
    """The live model where this server reads it, or None before there is one."""
    if not config.DB_PATH.exists():
        return None
    p = live()
    return shared.local_copy(p) if shared.on() and config.DB_PATH.is_symlink() else p


def model() -> Path:
    """The model to read: the one this request started with, or else the live one."""
    return _PINNED.get() or current() or config.DB_PATH


def model_key() -> float:
    """Cached answers are kept under this. A model never changes once it is built, so its file time names it."""
    return model().stat().st_mtime


@contextmanager
def pinned(path: Path | None = None):
    """Read one model from start to end, even if a new one goes live meanwhile, so a page can't mix the two."""
    token = _PINNED.set(path or current())
    try:
        yield
    finally:
        _PINNED.reset(token)


_OPENING = threading.Lock()


def connect(read_only: bool = False, path=None) -> duckdb.DuckDBPyConnection:
    path = path or model()
    path.parent.mkdir(parents=True, exist_ok=True)
    # One at a time: a second open of the same file can get DuckDB's shared database before the first has finished
    # setting it up, and then can't read pandas tables ("Table Function with name pandas_scan does not exist").
    with _OPENING:
        con = duckdb.connect(str(path), read_only=read_only)
    return limit(con)


def sql_text(name: str) -> str:
    return (config.SQL_DIR / "analytics" / f"{name}.sql").read_text()


def q(name: str, con=None, **params) -> pd.DataFrame:
    """Run sql/analytics/<name>.sql with $named parameters and return a DataFrame."""
    own = con is None
    con = con or connect(read_only=True)
    try:
        return con.execute(sql_text(name), params or None).df()
    finally:
        if own:
            con.close()


_MODEL_LOCK = threading.RLock()


def one_at_a_time(fn, lock=_MODEL_LOCK):
    """For slow, cached calculations: when several pages ask at once, the first works it out and the rest wait for
    that answer. Without this a cold start did the same work several times over and the pages timed out. One lock
    for all of them, because they call each other."""
    @functools.wraps(fn)
    def locked(*args, **kwargs):
        with lock:
            return fn(*args, **kwargs)
    return locked


def one_at_a_time_alone(fn):
    """The same with a lock of its own, for something quick that mustn't wait behind the slow models."""
    return one_at_a_time(fn, threading.RLock())


_SERIES: dict = {}


def promo_series(brand: str, segment: str, market: str, con=None) -> pd.DataFrame:
    """sql/analytics/promo_series.sql for one brand x segment x market, cached per model build
    (many views read the same series). Returns a copy: callers add columns."""
    key = (brand, segment, market, model_key())
    if key not in _SERIES:
        if len(_SERIES) > 20_000:
            _SERIES.clear()
        _SERIES[key] = q("promo_series", con, brand=brand, segment=segment, market=market)
    return _SERIES[key].copy()


def load_all_promo_series(con=None) -> None:
    """Read every series in one query, for work that needs them all: one query each took longer than the rest of it."""
    now = model_key()
    done = ("all", now)
    if done in _SERIES:
        return
    if len({k[-1] for k in _SERIES} - {now}) > 1:          # series of versions that aren't live any more
        _SERIES.clear()
    d = q("promo_series_all", con)
    for (brand, segment, market), g in d.groupby(["brand", "segment", "market"], sort=False):
        _SERIES[(brand, segment, market, now)] = g.drop(columns=["brand", "segment", "market"]).reset_index(drop=True)
    _SERIES[done] = True


def run_script(con, filename: str) -> None:
    con.execute((config.SQL_DIR / filename).read_text())
