"""End-to-end pipeline: map files -> stage -> quality checks -> model -> reconciliation.

Run:  python -m growthlens.pipeline
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from . import audit, calendar, company, weather, config, db, filecheck, mapping, prebuild, quality, shared, snapshots, state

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


STEPS = ("Reading the files", "Building the tables", "Checking the data", "Comparing with the numbers that are live",
         "Working out the planner", "Going live")


def run(approve: str = "", who: str = "command line", add: list[tuple[Path, Path]] = (), tell=lambda step: None,
        if_needed: bool = False) -> dict | None:
    """Build beside the live model, check it, work out the slow parts, then make it live in one step. If the check
    fails, snapshots.Held says why and the live model stays, unless `approve` gives a person's reason to go ahead.
    `add` is new files, each (where it is, where to keep it): they stay only if this goes live. `tell` hears each step.
    With if_needed, does nothing when another program or server has just built it."""
    with snapshots.one_at_a_time():
        started = time.time()
        if if_needed and not needed():
            return None
        try:
            if add:
                snapshots.bring_in(add)
            return _run(approve, who, tell, started)
        except BaseException as e:
            if shared.still_mine():                        # else whoever has the lock now does this
                snapshots.take_back_files()
            if not isinstance(e, company.NeedsData):
                record("held" if isinstance(e, snapshots.Held) else "failed", time.time() - started)
            raise


def _run(approve: str, who: str, tell, started: float) -> dict:
    if not collect_files()["syndicated"]:
        raise company.NeedsData("Load the market data first: every page is built on it")
    folder = snapshots.folder()
    folder.mkdir(parents=True, exist_ok=True)
    for p in folder.glob(".building-*"):                   # left by one that died
        p.unlink(missing_ok=True)
    building = folder / f".building-{uuid.uuid4().hex[:8]}.duckdb"
    models = building.with_suffix(".models.pkl")
    try:
        result = _build(building, tell)
        tell(STEPS[3])
        why = snapshots.problems(building)
        if why and not approve.strip():
            raise snapshots.Held(". ".join(why))
        tell(STEPS[4])
        if slow := prebuild.ahead(building):
            print(f"The planner wasn't worked out ahead ({slow}); its page does it when opened", file=sys.stderr)
        if not shared.still_mine():
            raise RuntimeError("The connection to the shared database was lost during the load, so another server may have "
                               "started one. Try again")
    except BaseException:
        for p in (building, models):
            p.unlink(missing_ok=True)
        raise
    tell(STEPS[5])
    new = folder / f"{result['run_id']}.duckdb"            # a version only from here on
    if models.exists():
        os.replace(models, new.with_suffix(".models.pkl"))
    os.replace(building, new)
    approved = {"approved": {"by": who, "note": approve.strip()[:300], "why": why}} if why else {}
    snapshots.publish(new, code=prebuild.code_version(), **approved)
    snapshots.keep_files()
    record("published", time.time() - started)
    if approved:
        audit.log("published_anyway", who, run_id=result["run_id"], note=approve.strip()[:300], why=why)
    return result


def record(result: str, seconds: float) -> None:
    with state.edit("last_load") as doc:
        doc.clear()
        doc.update(at=state.now(), result=result, seconds=round(seconds, 1))


def needed() -> bool:
    """False when the live model was made by this version of the code, so a restart needn't build it again."""
    if not config.DB_PATH.exists():
        return True
    return next((s.get("code") for s in snapshots.listing() if s["live"]), None) != prebuild.code_version()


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


def _build(path: Path, tell=lambda step: None) -> dict:
    tell(STEPS[0])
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

        tell(STEPS[1])
        db.run_script(con, "10_dimensions.sql")
        company.check_products(con)
        weeks = con.execute("SELECT count(*) FROM dim_week").fetchall()[0][0]
        if weeks < company.MIN_WEEKS:
            raise ValueError(f"The market data covers {weeks} weeks. Pages compare the latest 52 weeks with the 52 "
                             f"before, so it needs at least {company.MIN_WEEKS}")
        db.run_script(con, "20_facts.sql")
        db.run_script(con, "30_views.sql")
        tell(STEPS[2])
        result = quality.run_all(con, load_log)
        con.register("load_df", pd.DataFrame(load_log))
        con.execute("CREATE OR REPLACE TABLE load_log AS SELECT * FROM load_df")
        con.unregister("load_df")
        con.execute("CHECKPOINT")
        return result
    finally:
        con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="python -m growthlens.pipeline", description="Rebuild the model from the files")
    ap.add_argument("--approve", metavar="REASON", default="", help="publish even if the check before publishing finds something")
    ap.add_argument("--if-needed", action="store_true", help="only if there is no model, or another version of the code made it")
    args = ap.parse_args()
    try:
        if args.if_needed and not needed():
            print("The model is up to date")
        else:
            out = run(args.approve, if_needed=args.if_needed)
            print(json.dumps(out, indent=2) if out else "The model is up to date")
    except snapshots.Held as e:
        raise SystemExit(f"Built, but not published, because the numbers look wrong. {e}.\nThe old numbers are still live. "
                         'If the new ones are right: python -m growthlens.pipeline --approve "why"') from None
    except ValueError as e:                    # a problem with the files, in plain words
        raise SystemExit(str(e))
