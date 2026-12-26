"""Check a file before it is loaded: how many of its rows the app could use, and why not the rest.

    python -m growthlens.filecheck path/to/file.csv [--type pos]

Reads the file and the current model, and changes nothing: no mapping is saved, nothing is loaded.
The report holds counts and codes from the file, never its sales figures.

A row that fails one of these checks isn't an error to the database. It joins to nothing and
quietly disappears from the pages, which is why it has to be said out loud before loading.
"""
from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

import duckdb
import pandas as pd

from . import config, db, feeds, mapping

PROVINCES = "ON, QC, AB, BC, SK, MB, NS, NB, PE, NL"

# source type -> (what's wrong, SQL that is true for a bad row, column to quote examples from)
_WEEK = [("have no week the app can read (use YYYY-MM-DD or MM/DD/YYYY)", "week_ending IS NULL", None),
         ("have a week that doesn't end on a {weekday}, the day the rest of the data uses",
          "dayname(week_ending) <> '{weekday}'", "week_ending")]
_IN_RANGE = ("are outside the weeks in the market data ({first} to {last})",
             "dayname(week_ending) = '{weekday}' AND (week_ending < DATE '{first}' OR week_ending > DATE '{last}')",
             "week_ending")
_UPC = ("have a product code that isn't in the product list",
        "upc IS NULL OR upc12(upc) NOT IN (SELECT upc FROM dim_product)", "upc")
CHECKS = {
    "pos": [
        ("are from a retailer the app doesn't know",
         "banner IS NULL OR upper(banner) NOT IN (SELECT upper(banner) FROM dim_market)", "banner"),
        (f"have no province the app knows (it needs a two-letter code: {PROVINCES})",
         "province_region(province) IS NULL", "province"),
        _UPC, *_WEEK, _IN_RANGE,
        ("have no store number", "store IS NULL", None),
        ("have no readable unit count", "units IS NULL", None)],
    "syndicated": [
        ("have a market that isn't written \"Retailer - Region\" with a region of Ontario, Quebec, West or Atlantic",
         "market IS NULL OR trim(split_part(market, ' - ', 2)) NOT IN ('Ontario', 'Quebec', 'West', 'Atlantic')", "market"),
        _UPC, *_WEEK,
        ("have no readable sales or unit count", "dollars IS NULL OR units IS NULL", None)],
    "shipments": [
        ("have a customer that isn't written \"RETAILER DC ON\" for a retailer and region in the market data",
         """customer IS NULL OR NOT EXISTS (SELECT 1 FROM dim_market m
              WHERE upper(m.banner) = trim(regexp_extract(customer, '^(.*) DC ', 1))
                AND m.region = province_region(regexp_extract(customer, ' DC ([A-Z]{{2}})$', 1)))""", "customer"),
        ("have an item code that isn't in the product list or the approved aliases",
         """sku IS NULL OR (sku NOT IN (SELECT sku FROM dim_product WHERE sku IS NOT NULL)
                            AND sku NOT IN (SELECT alias_sku FROM sku_aliases))""", "sku"),
        *_WEEK, _IN_RANGE,
        ("have no readable case count", "cases IS NULL", None)],
    "panel": [("have a brand that isn't in the product list",
               "lower(brand) NOT IN (SELECT lower(brand) FROM dim_product)", "brand"),
              ("have no brand, or no readable penetration or buy rate",
               "brand IS NULL OR penetration_pct IS NULL OR buy_rate IS NULL", "brand")],
    "switching": [("have a brand that isn't in the product list",
                   "lower(from_brand) NOT IN (SELECT lower(brand) FROM dim_product)", "from_brand"),
                  ("have no brand, or no readable share",
                   "from_brand IS NULL OR to_brand IS NULL OR share_pct IS NULL", "from_brand")],
}


def check(mapped: pd.DataFrame, source_type: str, con=None) -> dict:
    """{"rows", "usable", "problems": [{"rows", "text", "examples"}]} for a mapped file.
    A row can fail several checks, so problem counts can add up to more than the rows left out."""
    own = con is None
    con = con or db.connect(read_only=True)
    try:
        cols = {f: "VARCHAR" if f in mapping.TEXT_FIELDS else "DATE" if f in mapping.DATE_FIELDS else "DOUBLE"
                for f in mapping.SCHEMAS[source_type]}
        con.register("check_raw", mapped)
        select = ", ".join(f"CAST({f if f in mapped else 'NULL'} AS {t}) AS {f}" for f, t in cols.items())
        first, last, weekday = con.execute(
            "SELECT min(week_ending), max(week_ending), dayname(min(week_ending)) FROM dim_week").fetchall()[0]
        fill = {"first": first, "last": last, "weekday": weekday}
        problems, bad = [], []
        src = f"(SELECT {select} FROM check_raw)"
        for text, sql, example in CHECKS[source_type]:
            cond = f"coalesce(({sql.format(**fill)}), false)"
            bad.append(cond)
            n = con.execute(f"SELECT count(*) FROM {src} WHERE {cond}").fetchall()[0][0]
            if not n:
                continue
            ex = [] if example is None else [str(r[0]) for r in con.execute(
                f"SELECT {example} FROM {src} WHERE {cond} AND {example} IS NOT NULL "
                f"GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 3").fetchall()]
            problems.append({"rows": n, "text": text.format(**fill), "examples": ex})
        usable = con.execute(f"SELECT count(*) FROM {src} WHERE NOT ({' OR '.join(bad)})").fetchall()[0][0]
        return {"rows": len(mapped), "usable": usable, "problems": problems}
    finally:
        if own:
            con.close()
        else:
            con.unregister("check_raw")


MAX_GAP_WEEKS = 4        # missing weeks in a row before market data is held for a person to confirm


def future_weeks(mapped: pd.DataFrame) -> list[str]:
    """Dates that haven't happened yet. The week in progress is allowed, since its week-ending date is still ahead."""
    limit = feeds.as_of() + timedelta(days=6)
    return sorted({str(d) for f in mapping.DATE_FIELDS if f in mapped for d in mapped[f].dropna() if d > limit})


def holds(mapped: pd.DataFrame, source_type: str) -> dict:
    """{"hold": [reasons], "approvable"}: dates that would move every page's numbers, so the file waits.

    The market data's first and last week set the calendar: one row a year ahead leaves the "latest 52 weeks" empty.
    A future date is always a mistake. A long gap can be real, so a person may approve it."""
    if future := future_weeks(mapped):
        return {"hold": [f"It has dates in the future: {', '.join(future[:3])}{' and more' if len(future) > 3 else ''}. "
                         "Correct them in the file, then load it again"], "approvable": False}
    if source_type != "syndicated" or "week_ending" not in mapped:
        return {"hold": [], "approvable": False}
    known: set = set()
    if config.DB_PATH.exists():
        con = db.connect(read_only=True)
        try:
            known = {w for (w,) in con.execute("SELECT DISTINCT week_ending FROM stg_syndicated "
                                               "WHERE week_ending IS NOT NULL").fetchall()}
        finally:
            con.close()
    far = timedelta(weeks=MAX_GAP_WEEKS + 1)
    gaps = lambda weeks: {(a, b) for a, b in zip(weeks, weeks[1:]) if b - a > far}
    new = sorted(gaps(sorted(known | set(mapped.week_ending.dropna()))) - gaps(sorted(known)))   # not ones already loaded
    return {"hold": [f"It leaves {(b - a).days // 7 - 1} weeks with no market data between {a} and {b}. Check the dates"
                     for a, b in new[:3]], "approvable": bool(new)}


def check_or_first(mapped: pd.DataFrame, source_type: str) -> dict:
    """check(), or for the first file of a new company, a check against its product list alone."""
    if config.DB_PATH.exists():
        return check(mapped, source_type)
    from . import company, pipeline
    if source_type != "syndicated":
        raise company.NeedsData("Load the market data first: the other files are matched to its retailers and weeks")
    con = pipeline.first_model(mapped)
    try:
        return check(mapped, source_type, con)
    finally:
        con.close()


def lines(result: dict) -> list[str]:
    out = [f"{result['usable']:,} of {result['rows']:,} rows can be used."]
    for p in result["problems"]:
        ex = f" For example: {', '.join(p['examples'])}." if p["examples"] else ""
        out.append(f"{p['rows']:,} rows {p['text']}.{ex}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check a file without loading it.")
    ap.add_argument("file", type=Path)
    ap.add_argument("--type", choices=list(mapping.SCHEMAS), help="source type, if the guess is wrong")
    a = ap.parse_args(argv)
    try:
        mapped, prop = mapping.map_file(a.file, a.type, save=False)
    except (OSError, ValueError) as e:
        print(f"Could not read {a.file.name}: {e}")
        return 2
    print(f"Read as: {prop['source_type']}")
    for f, m in prop["mapping"].items():
        print(f"  {f:<16} <- {m['column']}")
    if prop["missing_required"]:
        print(f"Can't be loaded yet: no column found for {', '.join(prop['missing_required'])}.")
        return 1
    try:
        result = check_or_first(mapped, prop["source_type"])
    except ValueError as e:                          # no product list, or no market data to match against yet
        print(e)
        return 2
    except duckdb.IOException:
        print("The model is in use by another program. Stop the app, then try again.")
        return 2
    print("\n".join(lines(result)))
    held = holds(mapped, prop["source_type"])["hold"]
    for reason in held:
        print(f"It would not be loaded as it is. {reason}.")
    return 0 if result["usable"] == result["rows"] and not held else 1


if __name__ == "__main__":
    sys.exit(main())
