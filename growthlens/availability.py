"""Out-of-stock signals from store POS (sql/analytics/oos_store_weeks.sql).

A store-item-week is flagged when it sold under 30% of what the store normally sells, while the
store still sent its other items (a store missing from the feed is a Data health issue, not an
out-of-stock). Back-to-back flagged weeks make one outage. Lost sales = expected minus actual
units, at the store's recent price.

Only retailers that send store POS can be checked. For the rest, falling %ACV in the syndicated
data is the nearest signal, and it is on Distribution gaps.

Why: Crisp's out-of-stock alerts; replica/recon.md, gap 7.
"""
from __future__ import annotations

import pandas as pd

from . import attributes, company, config
from .db import connect, one_at_a_time_alone, q

MIN_EXPECTED = 4      # units: below this a zero week can be chance
MAX_RATIO = 0.30      # sold under 30% of expected
CHRONIC = 3           # outages in 52 weeks that make a store-item a repeat problem
_CACHE: dict = {}


@one_at_a_time_alone
def store_weeks() -> pd.DataFrame:
    key = config.DB_PATH.stat().st_mtime
    if key not in _CACHE:
        _CACHE.clear()
        d = q("oos_store_weeks", min_expected=MIN_EXPECTED, max_ratio=MAX_RATIO)
        d["week_ending"] = pd.to_datetime(d.week_ending)
        _CACHE[key] = d
    return _CACHE[key].copy()


def latest_week() -> pd.Timestamp:
    con = connect(read_only=True)
    try:
        return pd.Timestamp(con.execute("SELECT max(week_ending) FROM fact_pos").fetchone()[0])
    finally:
        con.close()


def events(d: pd.DataFrame | None = None, latest: pd.Timestamp | None = None) -> pd.DataFrame:
    """One row per outage: back-to-back flagged weeks for one store and item."""
    d = store_weeks() if d is None else d
    latest = latest or latest_week()
    cols = ["banner", "region", "store", "upc", "description", "brand", "segment", "first_week", "last_week",
            "weeks", "kind", "lost_units", "lost_dollars", "still_out"]
    if d.empty:
        return pd.DataFrame(columns=cols)
    d = d.sort_values(["store", "upc", "week_ending"])
    new = d.groupby(["store", "upc"]).week_ending.diff().ne(pd.Timedelta(days=7))
    d["event"] = new.cumsum()
    e = d.groupby("event").agg(
        banner=("banner", "first"), region=("region", "first"), store=("store", "first"), upc=("upc", "first"),
        description=("description", "first"), brand=("brand", "first"), segment=("segment", "first"),
        first_week=("week_ending", "min"), last_week=("week_ending", "max"), weeks=("week_ending", "size"),
        kind=("kind", lambda k: "empty" if (k == "empty").all() else "low" if (k == "low").all() else "mixed"),
        lost_units=("lost_units", "sum"), lost_dollars=("lost_dollars", "sum"))
    e["still_out"] = e.last_week == latest
    return e[cols].sort_values("last_week", ascending=False).reset_index(drop=True)


def coverage() -> dict:
    con = connect(read_only=True)
    try:
        pos = [r[0] for r in con.execute("SELECT DISTINCT banner FROM fact_pos ORDER BY 1").fetchall()]
        allb = [r[0] for r in con.execute("SELECT DISTINCT banner FROM dim_market ORDER BY 1").fetchall()]
        stores = con.execute("SELECT count(DISTINCT store) FROM fact_pos").fetchone()[0]
    finally:
        con.close()
    return {"retailers": pos, "not_covered": [b for b in allb if b not in pos], "stores": int(stores)}


def _rec(df: pd.DataFrame) -> list[dict]:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    return df.round(2).to_dict(orient="records")


def view(banner: str = "All", attr: str = "All") -> dict:
    company.need("pos", "Availability")
    latest = latest_week()
    cov = coverage()
    if banner != "All" and banner not in cov["retailers"]:
        raise ValueError(f"No store POS from {banner}; store-level out-of-stocks need it "
                         f"(we have it from {', '.join(cov['retailers'])})")
    d = store_weeks()
    if banner != "All":
        d = d[d.banner == banner]
    if attr != "All":                                  # a product tag: only its items
        d = d[d.upc.isin(attributes.members(attr))]
    e = events(d, latest)
    y = latest - pd.Timedelta(weeks=52)
    q13 = latest - pd.Timedelta(weeks=13)
    e52 = e[e.last_week > y]
    d52 = d[d.week_ending > y]
    weekly = (d52.groupby("week_ending").agg(lost_dollars=("lost_dollars", "sum"), store_items=("upc", "size"))
              .reindex(pd.date_range(y + pd.Timedelta(weeks=1), latest, freq="7D"), fill_value=0)
              .rename_axis("week_ending").reset_index())
    by_item = (e52.groupby(["banner", "region", "upc", "description"])
               .agg(outages=("store", "size"), stores=("store", "nunique"), weeks_out=("weeks", "sum"),
                    lost_dollars=("lost_dollars", "sum"))
               .reset_index().sort_values("lost_dollars", ascending=False))
    rep = (e52.groupby(["banner", "region", "store", "upc", "description"])
           .agg(outages=("first_week", "size"), weeks_out=("weeks", "sum"), lost_dollars=("lost_dollars", "sum"),
                last_week=("last_week", "max"))
           .reset_index())
    chronic = rep[rep.outages >= CHRONIC].sort_values("lost_dollars", ascending=False)
    now = e[e.still_out]
    return {
        "latest_week": latest.strftime("%Y-%m-%d"), "banner": banner, "attr": attr, "coverage": cov,
        "summary": {"out_now": int(len(now)), "outages_13": int((e.last_week > q13).sum()),
                    "lost_13": float(d[d.week_ending > q13].lost_dollars.sum()),
                    "outages_52": int(len(e52)), "lost_52": float(d52.lost_dollars.sum()),
                    "chronic": int(len(chronic))},
        "out_now": _rec(now), "events": _rec(e52), "by_item": _rec(by_item), "chronic": _rec(chronic),
        "weekly": _rec(weekly),
        "method": (f"A store-item week is flagged when it sold under {MAX_RATIO:.0%} of what the store normally "
                   "sells, judged against the retailer's other stores in the same region that week, so promotions, "
                   "holidays and seasons cancel out. A store that sent no data that week is a Data health issue, "
                   f"not an out-of-stock. Needs at least {MIN_EXPECTED} units expected. Lost sales = expected "
                   "minus actual units at the store's recent price. Empty = no scans at all; low = a near-empty "
                   "shelf or a display problem."),
    }


def alert_metrics(by: str, weeks: int) -> pd.DataFrame:
    """Lost sales to possible out-of-stocks over the latest `weeks`, per retailer or market, for alerts."""
    latest = latest_week()
    d = store_weeks()
    if d.empty:
        return pd.DataFrame(columns=["scope", "oos_lost", "store_items", "out_now"])
    d = d[d.week_ending > latest - pd.Timedelta(weeks=weeks)]
    if d.empty:
        return pd.DataFrame(columns=["scope", "oos_lost", "store_items", "out_now"])
    d["scope"] = d.banner if by == "banner" else d.banner + " - " + d.region
    g = d.groupby("scope").agg(oos_lost=("lost_dollars", "sum"))
    g["store_items"] = d.drop_duplicates(["scope", "store", "upc"]).groupby("scope").size()
    g["out_now"] = d[d.week_ending == latest].groupby("scope").size().reindex(g.index, fill_value=0)
    return g.reset_index()
