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


def run_script(con, filename: str) -> None:
    con.execute((config.SQL_DIR / filename).read_text())
