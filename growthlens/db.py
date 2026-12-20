"""DuckDB connection helpers and the named-SQL loader (all analytics SQL lives in /sql)."""
from __future__ import annotations

import duckdb
import pandas as pd

from . import config


def connect(read_only: bool = False, path=None) -> duckdb.DuckDBPyConnection:
    path = path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(path), read_only=read_only)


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


_SERIES: dict = {}


def promo_series(brand: str, segment: str, market: str, con=None) -> pd.DataFrame:
    """sql/analytics/promo_series.sql for one brand x segment x market, cached per model build
    (many views read the same series). Returns a copy: callers add columns."""
    key = (brand, segment, market, config.DB_PATH.stat().st_mtime)
    if key not in _SERIES:
        if len(_SERIES) > 2000:
            _SERIES.clear()
        _SERIES[key] = q("promo_series", con, brand=brand, segment=segment, market=market)
    return _SERIES[key].copy()


def run_script(con, filename: str) -> None:
    con.execute((config.SQL_DIR / filename).read_text())
