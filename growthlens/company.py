"""Whose data is this? The company, its brands, and where each page starts.

The app runs on one data folder (GL_DATA_DIR). The demo's folder has no company.json and uses
the DEMO profile below. A real company gets a folder of its own, outside this repository:

    .venv/bin/python -m growthlens.company new ~/growth-lens-data/acme --name "Acme Foods"
    make real DATA=~/growth-lens-data/acme

company.json needs only a name. Everything else is read from the data (our brands are the ones
marked is_ours in the product list, a page starts on the biggest seller) unless the file says:

    premium_brand    one of our brands; without it the Premium page and its talking points stay off
    sibling_groups   {"buns": ["Hamburger Buns", "Hot Dog Buns"]}: segments whose items of ours
                     take sales from each other. A segment left out is a group of its own.
    assumptions      your own margins, fees and funding share, instead of the defaults in config.py:
                     {"gross_margin_pct": 0.42, "retailer_margin_pct": 0.28}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from . import config
from .db import one_at_a_time_alone

DEMO = {
    "name": "Maple Hearth Bakeries",
    "premium_brand": "Hearthstone",
    "sibling_groups": {g: [s for s, x in config.SIBLING_GROUP.items() if x == g]
                       for g in dict.fromkeys(config.SIBLING_GROUP.values())},
    "category": "bread",
    # where each page opens, chosen to show the demo's planted stories
    "start": {"price": ["Maple Hearth", "White Loaf"], "price_change_week": "2026-03-07",
              "promo": ["Maple Hearth", "Hamburger Buns", "Northway Grocers - Ontario"],
              "banner": "ValuMax", "region": "Ontario", "segment": "Hamburger Buns",
              "stream": ["Lakeshore Foods", "Quebec"]},
}
COLUMNS = {"promotions": ("promo_flag", "a promotion flag"),
           "distribution": ("acv", "distribution (%ACV)")}           # of the market data; pages can't do without
FEEDS = {"pos": "store sales by store (POS)", "shipments": "shipments",
         "panel": "household panel", "switching": "brand switching"}
PRODUCT_COLUMNS = ["upc", "sku", "description", "brand", "manufacturer", "segment", "category",
                   "units_per_case", "is_private_label", "is_ours", "base_price"]
STORE_COLUMNS = ["banner", "region", "store", "acv_weight"]
MIN_WEEKS = 104
PRICE_STEP = 0.03          # a regular-price rise smaller than this isn't called a price increase


class NeedsData(ValueError):
    """The page is fine; a file it needs hasn't been loaded."""


def settings() -> dict:
    return DEMO if config.IS_DEMO else config.PROFILE


def label() -> str:
    """The line printed on every page, report and export."""
    if config.IS_DEMO:
        return config.SYNTHETIC_LABEL
    return (f"Confidential: figures from the data files loaded for {settings()['name']}. "
            "Estimates and assumptions are marked.")


def sibling_groups() -> dict[str, str]:
    """segment -> group, for the segments that share one."""
    return {s: g for g, segs in (settings().get("sibling_groups") or {}).items() for s in segs}


def sibling_macro() -> str:
    """The same groups for SQL. The pipeline writes it into the model."""
    lit = lambda v: "'" + str(v).replace("'", "''") + "'"     # noqa: E731
    whens = " ".join(f"WHEN {lit(s)} THEN {lit(g)}" for s, g in sibling_groups().items())
    return "CREATE OR REPLACE MACRO sibling_group(seg) AS " + (f"CASE seg {whens} ELSE seg END" if whens else "seg")


_CACHE: dict = {}


@one_at_a_time_alone
def profile() -> dict:
    """Everything the pages and reports need to know about the company, cached per model build."""
    key = (str(config.DB_PATH), config.DB_PATH.stat().st_mtime)
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _read()
    return _CACHE[key]


def _read() -> dict:
    from .db import connect
    con = connect(read_only=True)
    try:
        rows = lambda sql, *p: con.execute(sql, list(p)).fetchall()      # noqa: E731
        brands = rows("""SELECT p.brand, bool_or(p.is_ours), bool_or(p.is_private_label)
                         FROM dim_product p LEFT JOIN v_sales s ON s.upc = p.upc AND s.l52_bucket = 'L52'
                         GROUP BY 1 ORDER BY sum(s.dollars) DESC NULLS LAST, 1""")
        ours = [b for b, o, _ in brands if o]
        lines = rows("""SELECT brand, segment FROM v_sales WHERE is_ours AND l52_bucket = 'L52'
                        GROUP BY 1, 2 ORDER BY sum(dollars) DESC, 1, 2""")
        promo = rows("""SELECT brand, segment, market FROM v_sales WHERE is_ours GROUP BY ALL
                        ORDER BY count(DISTINCT week_ending) FILTER (WHERE on_promo) DESC, sum(dollars) DESC, 1, 2, 3""")
        banner = rows("SELECT banner FROM v_sales WHERE is_ours GROUP BY 1 ORDER BY sum(dollars) DESC, 1")
        region = rows("SELECT region FROM v_sales WHERE is_ours GROUP BY 1 ORDER BY sum(dollars) DESC, 1")
        cats = [c for (c,) in rows("SELECT category FROM dim_product WHERE category IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC, 1")]
        latest = rows("SELECT max(week_ending) FROM dim_week")[0][0]
        years = [y for (y,) in rows("SELECT DISTINCT year FROM dim_week ORDER BY 1")]
        empty = [f for f, t in (("pos", "fact_pos"), ("shipments", "fact_shipments"), ("panel", "fact_panel"),
                                ("switching", "fact_switching")) if not rows(f"SELECT 1 FROM {t} LIMIT 1")]
        empty += [k for k, (col, _) in COLUMNS.items() if not rows(f"SELECT 1 FROM stg_syndicated WHERE {col} IS NOT NULL LIMIT 1")]
    finally:
        con.close()
    s = settings()
    st = s.get("start") or {}
    premium = s.get("premium_brand")
    line = list(lines[0]) if lines else [ours[0] if ours else "", ""]
    out = {
        "name": s["name"], "demo": config.IS_DEMO, "label": label(), "our_brands": ours,
        "private_label_brands": [b for b, _, p in brands if p],
        "competitors": [b for b, o, p in brands if not o and not p],
        "premium_brand": premium if premium in ours else None,
        "category": s.get("category") or (cats[0].lower() if len(cats) == 1 else "the category"),
        "latest_week": str(latest), "years": years, "next_year": latest.year + 1,
        "missing": empty,
        "start": {"price": line, "promo": list(promo[0]) if promo else [*line, ""],
                  "banner": banner[0][0] if banner else "", "region": region[0][0] if region else "Ontario",
                  "segment": line[1], **st},
    }
    out["start"].setdefault("stream", [out["start"]["banner"], out["start"]["region"]])
    return out


def lacks(what: str) -> bool:
    """Is this file, or this column of the market data, missing? Then "none found" would be a false statement."""
    return what in profile()["missing"]


def need(feed: str, what: str) -> None:
    """Stop with a plain message when a page's file hasn't been loaded."""
    if lacks(feed):
        if feed in COLUMNS:
            raise NeedsData(f"{what} needs {COLUMNS[feed][1]} in the market data, and the file has none")
        raise NeedsData(f"{what} needs {FEEDS[feed]}, which hasn't been loaded. Add it on Sources and mapping")


def price_change_week(brand: str, segment: str) -> str | None:
    """The week our regular price rose: set in the profile, else the biggest lasting step up in the
    data (8-week medians either side) if it is at least 3%. None if there wasn't one."""
    if lacks("promotions"):                    # deals would look like price changes
        return None
    fixed = (settings().get("start") or {}).get("price_change_week")
    if fixed:
        return fixed
    from .db import connect
    con = connect(read_only=True)
    try:
        d = con.execute("""SELECT week_ending, sum(base_price * units) / nullif(sum(units), 0) AS p FROM v_sales
                           WHERE brand = ? AND segment = ? AND NOT on_promo GROUP BY 1 ORDER BY 1""", [brand, segment]).df()
    finally:
        con.close()
    if len(d) < 17:
        return None
    before = d.p.rolling(8).median().shift(1)
    after = d.p[::-1].rolling(8).median()[::-1]
    # of the weeks tied for the biggest step, the first where the price itself is already at the new level
    step = (after / before - 1).where((d.p / before - 1) >= PRICE_STEP / 2)
    if step.isna().all() or step.max() < PRICE_STEP:
        return None
    return str(pd.Timestamp(d.week_ending[step.idxmax()]).date())


# ------------------------------------------------------------------ the two lists behind everything
def read_products() -> pd.DataFrame:
    return _read_list("product_master.csv", PRODUCT_COLUMNS, ("sku", "units_per_case", "manufacturer", "category", "base_price"))


def read_stores() -> pd.DataFrame:
    """The store list; empty when there is none (only store sales use it)."""
    if not (config.RAW_DIR / "store_master.csv").exists():
        return pd.DataFrame(columns=STORE_COLUMNS, dtype="string")
    return _read_list("store_master.csv", STORE_COLUMNS, ())


def _read_list(name: str, columns: list[str], optional: tuple) -> pd.DataFrame:
    path = config.RAW_DIR / name
    if not path.exists():
        raise NeedsData(f"There is no product list yet. Fill in {path}")
    df = pd.read_csv(path, dtype=str)
    missing = [c for c in columns if c not in df and c not in optional]
    if missing:
        raise ValueError(f"{name} has no column called {', '.join(missing)}")
    for c in columns:
        if c not in df:
            df[c] = None
    return df


def check_products(con) -> None:
    """The product list decides whose brands are ours and joins to every sale, so stop on a bad one."""
    if not con.execute("SELECT count(*) FROM dim_product").fetchall()[0][0]:
        raise NeedsData(f"The product list is empty. Fill in {config.RAW_DIR / 'product_master.csv'}")
    dup = con.execute("SELECT upc FROM dim_product GROUP BY 1 HAVING count(*) > 1 ORDER BY 1 LIMIT 3").fetchall()
    if dup:
        raise ValueError(f"product_master.csv lists a UPC more than once, which would count its sales twice: "
                         f"{', '.join(u for (u,) in dup)}")
    blank = con.execute("SELECT count(*) FROM dim_product WHERE brand IS NULL OR segment IS NULL OR description IS NULL "
                        "OR is_ours IS NULL OR is_private_label IS NULL").fetchall()[0][0]
    if blank:
        raise ValueError(f"{blank} rows in product_master.csv have no brand, segment, description, is_ours or is_private_label")
    ours = [b for (b,) in con.execute("SELECT DISTINCT brand FROM dim_product WHERE is_ours ORDER BY 1").fetchall()]
    if not ours:
        raise ValueError("No product in product_master.csv is marked is_ours = True, so there is no 'us' to report on")
    if config.IS_DEMO and set(ours) != set(config.OUR_BRANDS):
        raise ValueError(f"This folder ({config.DATA_DIR}) holds another company's data but has no company.json, so the app "
                         "would label it as the demo. Set the folder up with: python -m growthlens.company new FOLDER --name NAME")
    known = {s for (s,) in con.execute("SELECT DISTINCT segment FROM dim_product").fetchall()}
    if not config.IS_DEMO and (unknown := sorted(set(sibling_groups()) - known)):
        raise ValueError(f"company.json groups segments that aren't in the product list: {', '.join(unknown)}")
    premium = settings().get("premium_brand")
    if premium and premium not in ours:
        raise ValueError(f"company.json names '{premium}' as the premium brand, but our brands are {', '.join(ours)}")


def ready() -> bool:
    """Is there enough to build a model: a filled-in product list and market data?"""
    from .pipeline import collect_files
    try:
        return len(read_products()) > 0 and bool(collect_files()["syndicated"])
    except NeedsData:
        return False


# ------------------------------------------------------------------ setting up a folder
def new(folder: Path, name: str, premium: str | None = None) -> Path:
    folder = folder.expanduser().resolve()
    name = " ".join(name.split())
    if not name:
        raise ValueError("Give the company a name")
    if folder.is_relative_to(config.ROOT):
        raise ValueError(f"Choose a folder outside {config.ROOT}: that code is published, so real data shouldn't sit in it")
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} already has files in it. Choose a new folder")
    for d in ("raw", "inbox"):
        (folder / d).mkdir(parents=True, exist_ok=True)
    body = {"name": name, "sibling_groups": {}, "assumptions": {k: config.ASSUMPTIONS[k] for k in (
        "gross_margin_pct", "retailer_margin_pct", "promo_fixed_fee", "trade_funded_pct", "listing_fee_per_item_market")}}
    if premium:
        body["premium_brand"] = premium
    (folder / "company.json").write_text(json.dumps(body, indent=2))
    (folder / "raw" / "product_master.csv").write_text(",".join(PRODUCT_COLUMNS) + "\n")
    (folder / "raw" / "store_master.csv").write_text(",".join(STORE_COLUMNS) + "\n")
    (folder / "sku_aliases.csv").write_text("alias_sku,sku,approved_by,approved_on,note\n")
    return folder


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Set up a separate data folder for a real company.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("folder", type=Path)
    n.add_argument("--name", required=True)
    n.add_argument("--premium", help="which of your brands is the premium one (optional)")
    sub.add_parser("check", help="say which company GL_DATA_DIR holds; fails if it isn't a company folder")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        if config.IS_DEMO:
            print(f"{config.DATA_DIR} has no company.json. Set the folder up first:\n"
                  "  .venv/bin/python -m growthlens.company new FOLDER --name \"Company name\"")
            return 1
        print(f"{settings()['name']}: {config.DATA_DIR}")
        return 0
    try:
        folder = new(a.folder, a.name, a.premium)
    except ValueError as e:
        print(e)
        return 1
    print(f"Created {folder}\n"
          f"1. Fill in the product list:  {folder / 'raw' / 'product_master.csv'}\n"
          f"2. If you have store sales, fill in the store list:  {folder / 'raw' / 'store_master.csv'}\n"
          f"3. Put your own margins and fees in:  {folder / 'company.json'}\n"
          f"4. Start the app on it:  make real DATA=\"{folder}\"\n"
          "5. Load the market data first on Sources and mapping, then any other files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
