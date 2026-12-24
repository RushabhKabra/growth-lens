"""Store-level view from store POS: every store's sales of our items, how it does for its size,
what it carries, and its out-of-stock history.

The size index compares a store's share of our sales in its retailer-region with its share of the
retailer's volume there (acv_weight from the store master): 100 = sells what its size predicts.
A low index usually means missing items, out-of-stocks, or a store whose shoppers buy elsewhere.

Only retailers that send store POS have stores here. A store in the store master with no rows has
no sales of our items in the data: either we aren't listed there, or the feed doesn't send it
(Data health checks the feed against the other sources).

Why: Crisp's store-level drill-down; replica/recon.md, gap 6.
"""
from __future__ import annotations

import pandas as pd

from . import availability, company
from .db import connect, q

LISTING_GAP_CARRY = 0.5      # an item most of the region's stores sell, missing here, is a listing gap
LOW_INDEX = 90


def _rec(df: pd.DataFrame) -> list[dict]:
    """JSON-ready rows: dates as YYYY-MM-DD, missing values as None, floats rounded."""
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    df = df.astype(object).where(df.notna(), None)
    return [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in df.to_dict("records")]


def markets() -> list[dict]:
    con = connect(read_only=True)
    try:
        d = con.execute("SELECT DISTINCT banner, region FROM dim_store ORDER BY 1, 2").df()
    finally:
        con.close()
    return d.to_dict("records")


def _status(r) -> str:
    if pd.isna(r.weekly_dollars):
        return "no_data"
    if r.weeks_l52 < 52:
        return "feed_gap"
    return "ok"


def scorecard(banner: str = "All", region: str = "All") -> dict:
    company.need("pos", "The store view")
    mk = pd.DataFrame(markets(), columns=["banner", "region"])
    if mk.empty:
        raise company.NeedsData("The store view needs the store list (store_master.csv), which is empty")
    if banner != "All" and banner not in set(mk.banner):
        raise ValueError(f"No store POS from {banner}; we have it from {', '.join(sorted(set(mk.banner)))}")
    if region != "All" and region not in set(mk[mk.banner == banner].region if banner != "All" else mk.region):
        raise ValueError(f"No stores for {banner} in {region}")
    s = q("store_scorecard", banner=banner, region=region)
    e = availability.events()
    y = availability.latest_week() - pd.Timedelta(weeks=52)
    lost = e[e.last_week > y].groupby("store").agg(oos_outages=("store", "size"), oos_lost=("lost_dollars", "sum"))
    s = s.join(lost, on="store")
    s["oos_outages"] = s.oos_outages.fillna(0).astype(int)
    s["oos_lost"] = s.oos_lost.fillna(0.0)
    s["status"] = [_status(r) for r in s.itertuples()]
    data = s[s.status != "no_data"]
    return {
        "banner": banner, "region": region, "markets": mk.to_dict("records"),
        "summary": {"stores": int(len(s)), "with_data": int(len(data)), "no_data": int((s.status == "no_data").sum()),
                    "feed_gaps": int((s.status == "feed_gap").sum()),
                    "dollars_l52": float(data.dollars_l52.sum()),
                    "median_yoy": None if data.yoy_pct.isna().all() else float(data.yoy_pct.median()),
                    "low_index": int((data.size_index < LOW_INDEX).sum())},
        "stores": _rec(s.drop(columns=["weekly_dollars"])),
        "method": ("Our sales only: the retailer's store feed carries our items, not the whole category. "
                   "Size index = the store's share of our weekly sales in its retailer-region divided by its share "
                   "of the retailer's volume there (from the store master); 100 = sells what its size predicts. "
                   "Year-on-year counts only weeks the store sent data in both years. A store with no data has no "
                   "sales of our items in the feed: we may not be listed there, or the feed may leave it out "
                   "(see Data health)."),
    }


def detail(store: str) -> dict:
    con = connect(read_only=True)
    try:
        row = con.execute("SELECT banner, region FROM dim_store WHERE store = ?", [store]).fetchone()
    finally:
        con.close()
    if row is None:
        raise ValueError(f"Unknown store '{store}'")
    banner, region = row
    sc = scorecard(banner, region)
    me = next(s for s in sc["stores"] if s["store"] == store)
    items = q("store_items", store=store)
    items["listing_gap"] = (~items.carried) & (items.region_carry_pct.fillna(0) >= LISTING_GAP_CARRY)
    items["est_annual_if_listed"] = items.est_weekly_if_listed * 52
    gaps = items[items.listing_gap]
    trend = q("store_trend", store=store)
    e = availability.events()
    outages = e[e.store == store]
    peers = [{"store": s["store"], "size_index": s["size_index"], "me": s["store"] == store}
             for s in sc["stores"] if s["size_index"] is not None]
    why = []
    if me["status"] == "no_data":
        why.append("No sales of our items in the feed. Either we aren't listed in this store or the feed leaves it "
                   "out; check the listing with the retailer and the feed on Data health. If we aren't listed, the "
                   f"{len(gaps)} items most {banner} {region} stores sell would be worth about "
                   f"${gaps.est_annual_if_listed.sum():,.0f} a year at this store's size.")
    elif len(gaps):
        why.append(f"{len(gaps)} item{'s' if len(gaps) != 1 else ''} most {banner} {region} stores sell "
                   f"{'are' if len(gaps) != 1 else 'is'} not on shelf here: about "
                   f"${gaps.est_annual_if_listed.sum():,.0f} a year at this store's size.")
    if len(outages):
        why.append(f"{len(outages)} possible out-of-stock{'s' if len(outages) != 1 else ''} "
                   f"cost about ${outages.lost_dollars.sum():,.0f} (see Availability).")
    if me["status"] == "feed_gap":
        why.append(f"The feed is missing {52 - int(me['weeks_l52'])} of the latest 52 weeks for this store; "
                   "year-on-year uses only weeks with data in both years.")
    return {"store": me, "banner": banner, "region": region, "why": why, "peers": peers,
            "trend": _rec(trend), "items": _rec(items), "outages": _rec(outages),
            "listing_gap_sales": float(gaps.est_annual_if_listed.sum())}
