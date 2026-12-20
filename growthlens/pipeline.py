"""End-to-end pipeline: map files -> stage -> quality checks -> model -> reconciliation.

Run:  python -m growthlens.pipeline
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import calendar, weather, config, db, mapping, quality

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
    df = pd.concat([f.assign(load_seq=i) for i, f in enumerate(frames)], ignore_index=True)
    if source_type == "pos":
        df["banner"] = df.banner.str.upper()  # retailers spell their own name differently file to file
    con.register("tmp_stage", df)
    con.execute(f"CREATE OR REPLACE TABLE stg_{source_type} AS SELECT * FROM tmp_stage")
    con.unregister("tmp_stage")


def collect_files() -> dict[str, list[Path]]:
    """Default raw files plus anything uploaded through the Data hub or the inbox
    (uploads/<type>/), oldest first so the newest file wins on overlapping keys."""
    files = {t: [config.RAW_DIR / f] for t, f in DEFAULT_FILES.items()}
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


def run() -> dict:
    """Builds into a side file, then swaps it in, so readers never see a half-built model."""
    with _LOCK:
        building = config.DB_PATH.with_suffix(".building.duckdb")
        building.unlink(missing_ok=True)
        result = _build(building)
        os.replace(building, config.DB_PATH)
        return result


def _build(path: Path) -> dict:
    con = db.connect(path=path)
    load_log = []
    try:
        db.run_script(con, "00_macros.sql")
        for name in ("product_master", "store_master"):
            df = pd.read_csv(config.RAW_DIR / f"{name}.csv", dtype=str)
            con.register("tmp", df)
            con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM tmp")
            con.unregister("tmp")
        # reference data: provincial holiday calendar 2024-2035 and weekly weather by region
        hol = calendar.holidays_table()
        wx, wx_source = weather.weekly_history()
        con.register("tmp", hol)
        con.execute("CREATE OR REPLACE TABLE dim_holiday AS SELECT * FROM tmp")
        con.unregister("tmp")
        con.register("tmp", wx.assign(source=wx_source))
        con.execute("CREATE OR REPLACE TABLE fact_weather AS SELECT * FROM tmp")
        con.unregister("tmp")
        alias = pd.read_csv(config.ROOT / "config" / "sku_aliases.csv", dtype=str)
        con.register("tmp", alias)
        con.execute("CREATE OR REPLACE TABLE sku_aliases AS SELECT * FROM tmp")
        con.unregister("tmp")

        for source_type, paths in collect_files().items():
            frames = []
            for p in paths:
                mapped, proposal = mapping.map_file(p, source_type)
                frames.append(mapped)
                first, last = _week_span(mapped)
                load_log.append({"file": p.name, "source_type": source_type, "rows": proposal["rows"],
                                 "reused_saved_mapping": proposal["reused_saved_mapping"],
                                 "load_seq": len(frames) - 1,
                                 "arrived_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"),
                                 "first_week": first, "last_week": last})
            stage(con, source_type, frames)

        db.run_script(con, "10_dimensions.sql")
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
    print(json.dumps(run(), indent=2))
