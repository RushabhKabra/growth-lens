"""End-to-end pipeline: map files -> stage -> quality checks -> model -> reconciliation.

Run:  python -m growthlens.pipeline
"""
from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

try:
    import fcntl
except ImportError:
    fcntl = None

from . import calendar, company, weather, config, db, filecheck, mapping, quality

DEFAULT_FILES = {
    "syndicated": "syndicated_market.csv",
    "pos": "pos_store_weekly.csv",
    "shipments": "shipments.xlsx",
    "panel": "panel_brand.csv",
    "switching": "panel_switching.csv",
}


def stage(con, source_type: str, frames: list[pd.DataFrame]) -> None:
    # load_seq = the file's position in load order (raw file first, then uploads oldest to newest).
    # When two files carry the same key, the later file wins (sql/20_facts.sql): a resend replaces.
    # A source with no file, or a column the file doesn't have, becomes empty columns of the right type,
    # so the rest of the model builds without it.
    types = {f: "VARCHAR" if f in mapping.TEXT_FIELDS else "DATE" if f in mapping.DATE_FIELDS else "DOUBLE"
             for f in mapping.SCHEMAS[source_type]}
    if not frames:
        con.execute(f"CREATE OR REPLACE TABLE stg_{source_type} "
                    f"({', '.join(f'{f} {t}' for f, t in types.items())}, load_seq BIGINT)")
        return
    df = pd.concat([f.assign(load_seq=i) for i, f in enumerate(frames)], ignore_index=True)
    if source_type == "pos":
        df["banner"] = df.banner.str.upper()  # retailers spell their own name differently file to file
    absent = "".join(f", CAST(NULL AS {t}) AS {f}" for f, t in types.items() if f not in df)
    con.register("tmp_stage", df)
    con.execute(f"CREATE OR REPLACE TABLE stg_{source_type} AS SELECT *{absent} FROM tmp_stage")
    con.unregister("tmp_stage")


def collect_files() -> dict[str, list[Path]]:
    """Default raw files plus anything uploaded through the Data hub or the inbox
    (uploads/<type>/), oldest first so the newest file wins on overlapping keys."""
    files = {t: [p for p in [config.RAW_DIR / f] if p.exists()] for t, f in DEFAULT_FILES.items()}
    for t in DEFAULT_FILES:
        d = config.UPLOAD_DIR / t
        if d.exists():
            files[t] += sorted((p for p in d.iterdir() if p.suffix.lower() in (".csv", ".xlsx")),
                               key=lambda p: (p.stat().st_mtime, p.name))
    return files


def _week_span(mapped: pd.DataFrame) -> tuple[str | None, str | None]:
    col = "week_ending" if "week_ending" in mapped else "period_end" if "period_end" in mapped else None
    if col is None or mapped[col].dropna().empty:
        return None, None
    return str(mapped[col].min()), str(mapped[col].max())


_LOCK = threading.Lock()


@contextmanager
def _one_build():
    """One rebuild at a time, whichever program asks: the app, `make weekly` or a scheduled job. The others wait.
    The system frees the lock if its holder dies, so a crash can't leave it stuck."""
    with _LOCK:
        if fcntl is None:                                  # Windows: one program at a time is up to the user
            yield
            return
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with config.DB_PATH.with_suffix(".lock").open("w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            yield


def run() -> dict:
    """Builds into a side file, then swaps it in, so readers never see a half-built model."""
    with _one_build():
        if not collect_files()["syndicated"]:
            raise company.NeedsData("Load the market data first: every page is built on it")
        building = config.DB_PATH.with_suffix(".building.duckdb")
        building.unlink(missing_ok=True)
        try:
            result = _build(building)
        except BaseException:
            building.unlink(missing_ok=True)
            raise
        os.replace(building, config.DB_PATH)
        return result


def load_lists(con) -> None:
    """The product and store lists, and the SQL helpers that depend on the company."""
    db.run_script(con, "00_macros.sql")
    con.execute(company.sibling_macro())
    for name, df in (("product_master", company.read_products()), ("store_master", company.read_stores())):
        con.register("tmp", df)
        cols = ", ".join(f"CAST({c} AS VARCHAR) AS {c}" for c in df.columns)     # an all-empty column has no type
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT {cols} FROM tmp")
        con.unregister("tmp")


def first_model(mapped: pd.DataFrame):
    """Just enough model, in memory, to check a first market data file against the product list."""
    con = duckdb.connect(":memory:")
    try:
        load_lists(con)
        stage(con, "syndicated", [mapped])
        db.run_script(con, "10_dimensions.sql")
        company.check_products(con)
        return con
    except BaseException:
        con.close()
        raise


def _build(path: Path) -> dict:
    con = db.connect(path=path)
    load_log = []
    try:
        load_lists(con)
        # reference data: provincial holiday calendar 2024-2035 and weekly weather by region
        hol = calendar.holidays_table()
        wx, wx_source = weather.weekly_history()
        con.register("tmp", hol)
        con.execute("CREATE OR REPLACE TABLE dim_holiday AS SELECT * FROM tmp")
        con.unregister("tmp")
        con.register("tmp", wx.assign(source=wx_source))
        con.execute("CREATE OR REPLACE TABLE fact_weather AS SELECT * FROM tmp")
        con.unregister("tmp")
        alias = pd.read_csv(config.alias_path(), dtype=str)
        con.register("tmp", alias)
        con.execute("CREATE OR REPLACE TABLE sku_aliases AS SELECT * FROM tmp")
        con.unregister("tmp")

        for source_type, paths in collect_files().items():
            frames = []
            for p in paths:
                mapped, proposal = mapping.map_file(p, source_type)
                if future := filecheck.future_weeks(mapped):         # would move every page's "latest 52 weeks"
                    raise ValueError(f"{p.name} has dates in the future: {', '.join(future[:3])}. Correct or remove "
                                     f"the file ({config.rel(p)}), then run this again")
                frames.append(mapped)
                first, last = _week_span(mapped)
                load_log.append({"file": p.name, "source_type": source_type, "rows": proposal["rows"],
                                 "reused_saved_mapping": proposal["reused_saved_mapping"],
                                 "load_seq": len(frames) - 1,
                                 "arrived_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"),
                                 "first_week": first, "last_week": last})
            stage(con, source_type, frames)

        db.run_script(con, "10_dimensions.sql")
        company.check_products(con)
        weeks = con.execute("SELECT count(*) FROM dim_week").fetchall()[0][0]
        if weeks < company.MIN_WEEKS:
            raise ValueError(f"The market data covers {weeks} weeks. Pages compare the latest 52 weeks with the 52 "
                             f"before, so it needs at least {company.MIN_WEEKS}")
        db.run_script(con, "20_facts.sql")
        db.run_script(con, "30_views.sql")
        result = quality.run_all(con, load_log)
        con.register("load_df", pd.DataFrame(load_log))
        con.execute("CREATE OR REPLACE TABLE load_log AS SELECT * FROM load_df")
        con.unregister("load_df")
        con.execute("CHECKPOINT")
        return result
    finally:
        con.close()


if __name__ == "__main__":
    try:
        print(json.dumps(run(), indent=2))
    except ValueError as e:                    # a problem with the files, in plain words
        raise SystemExit(str(e))
