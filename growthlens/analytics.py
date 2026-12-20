"""Analysis functions shared by the API and the weekly report.

SQL does the aggregation (sql/analytics/*.sql); Python does what SQL is bad at
(baselines, regression, ranking). Every number the UI or report shows comes from here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config, metrics
from .db import connect, q

A = config.ASSUMPTIONS


def _records(df: pd.DataFrame) -> list[dict]:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    df = df.replace([np.inf, -np.inf], np.nan).astype(object).where(df.notna(), None)
    return df.to_dict(orient="records")


def filters() -> dict:
    con = connect(read_only=True)
    try:
        get = lambda sql: [r[0] for r in con.execute(sql).fetchall()]
        return {
            "brands": get("SELECT DISTINCT brand FROM dim_product ORDER BY 1"),
            "our_brands": get("SELECT DISTINCT brand FROM dim_product WHERE is_ours ORDER BY 1"),
            "segments": get("SELECT DISTINCT segment FROM dim_product ORDER BY 1"),
            "our_segments": get("SELECT DISTINCT brand || '|' || segment FROM dim_product WHERE is_ours ORDER BY 1"),
            "banners": get("SELECT DISTINCT banner FROM dim_market ORDER BY 1"),
            "markets": get("SELECT market FROM dim_market ORDER BY 1"),
            "regions": get("SELECT DISTINCT region FROM dim_market ORDER BY 1"),
            "latest_week": str(con.execute("SELECT max(week_ending) FROM dim_week").fetchone()[0]),
        }
    finally:
        con.close()


# ------------------------------------------------------------------ overview / sales (C)
def overview() -> dict:
    k = q("overview_kpis").iloc[0]
    dq = q("quality_summary")
    con = connect(read_only=True)
    try:
        lfl = con.execute("SELECT count(DISTINCT (market, week_ending)), string_agg(DISTINCT market, ', ') "
                          "FROM v_lfl_excluded").fetchone()
    finally:
        con.close()
    return {
        "latest_week": str(pd.Timestamp(k.latest_week).date()),
        "our_dollars_l52": float(k.our_dollars_l52),
        "our_yoy": metrics.yoy(k.our_dollars_l52, k.our_dollars_p52),
        "our_units_yoy": metrics.yoy(k.our_units_l52, k.our_units_p52),
        "cat_yoy": metrics.yoy(k.cat_dollars_l52, k.cat_dollars_p52),
        "our_share_l52": float(k.our_share_l52),
        "our_share_chg_pts": metrics.share_change_pts(k.our_share_l52, k.our_share_p52),
        "pl_share_l52": float(k.pl_share_l52),
        "pl_share_chg_pts": metrics.share_change_pts(k.pl_share_l52, k.pl_share_p52),
        "latest_week_dollars": float(k.our_latest),
        "latest_week_yoy": metrics.yoy(k.our_latest, k.our_latest_ya),
        "dq_high": int(dq[dq.severity == "high"].issues.sum()),
        "dq_total": int(dq.issues.sum()),
        "share_basis": "dollar share",
        "lfl_excluded_market_weeks": int(lfl[0] or 0),
        "lfl_excluded_markets": lfl[1] or "",
    }


def sales(dim: str = "brand", scope: str = "ours", brand: str = "All") -> dict:
    return {
        "trend": _records(q("sales_trend", scope=scope, brand=brand)),
        "by": _records(q("sales_by", dim=dim, scope=scope)),
        "dim": dim, "scope": scope,
    }


# ------------------------------------------------------------------ market share (D)
def share(segment: str = "All", region: str = "All") -> dict:
    """Dollar share, like-for-like L52 vs P52. "Who took our share" comes from panel
    switching (households that actually moved), not from splitting our loss across
    gainers, which adds up by construction (Council 2 fix 7)."""
    con = connect(read_only=True)
    try:
        trend = q("share_trend", con, segment=segment, region=region)
        chg = q("share_change", con, segment=segment, region=region)
        ours = con.execute("SELECT DISTINCT brand FROM dim_product WHERE is_ours").df().brand.tolist()
        sw = con.execute("SELECT from_brand, to_brand, share_pct, comparison, region FROM fact_switching "
                         "WHERE from_brand IN (SELECT unnest(?::VARCHAR[])) ORDER BY from_brand, share_pct DESC",
                         [ours]).df()
        excluded = con.execute("SELECT count(DISTINCT (market, week_ending)) FROM v_lfl_excluded").fetchone()[0]
    finally:
        con.close()
    our_change = float(chg[chg.is_ours].share_chg_pts.sum())
    gainers = chg[(~chg.is_ours) & (chg.share_chg_pts > 0)][["brand", "share_chg_pts"]]
    return {"trend": _records(trend), "change": _records(chg), "our_change_pts": our_change,
            "switching": _records(sw), "gainers": _records(gainers.rename(columns={"share_chg_pts": "gain_pts"})),
            "lfl_excluded_market_weeks": int(excluded or 0),
            "method": "Dollar share, like-for-like: a market-week counts only if the same market has data 52 weeks "
                      "away. Where lost volume went comes from the household panel's switching data "
                      "(Total Canada); it is not split out by segment or region."}


# ------------------------------------------------------------------ pricing (E)
def pricing(brand: str = "Maple Hearth", segment: str = "White Loaf") -> dict:
    con = connect(read_only=True)
    try:
        trend = q("price_trend", con, segment=segment)
        gaps = q("price_gaps", con)
        inp = q("elasticity_input", con, brand=brand, segment=segment)
    finally:
        con.close()
    est = metrics.log_log_elasticity(inp) if len(inp) > 30 else None
    return {"trend": _records(trend), "gaps": _records(gaps), "elasticity": est,
            "brand": brand, "segment": segment,
            "method": "OLS on logs, one row per UPC x market x week, with series fixed effects, "
                      "promo terms, two seasonal harmonics and a linear trend. 95% CI from robust (HC1) errors."}


# ------------------------------------------------------------------ promotions (F)
def promo_events(series: pd.DataFrame, list_price: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Baseline, incremental, dip and ROI per promo event for one market's weekly series.

    `series` comes from sql/analytics/promo_series.sql: one row per calendar week, NULL
    units for missing weeks, and a competitor_promo flag.
    """
    s = series.reset_index(drop=True).copy()
    s["units"] = s.units.astype(float)
    post_weeks = A["post_promo_weeks"]
    exclude = s.competitor_promo.astype(bool) if "competitor_promo" in s else None
    s["baseline"] = metrics.baseline(s.units, s.on_promo, A["baseline_window_weeks"], post_weeks, exclude)
    s["incremental"] = np.where(s.on_promo, metrics.incremental(s.units, s.baseline), 0.0)
    events, prev = [], False
    for i, r in s.iterrows():
        if r.on_promo and not prev:
            events.append({"event": len(events) + 1, "start": r.week_ending, "rows": []})
        if r.on_promo:
            events[-1]["rows"].append(i)
        prev = bool(r.on_promo)
    out = []
    net_price = list_price * (1 - A["retailer_margin_pct"])
    unit_margin = net_price * A["gross_margin_pct"]
    for e in events:
        rows = s.loc[e["rows"]]
        if rows.units.isna().any():
            continue                                     # a promo week with no data can't be measured
        # dip window: the next `post_weeks` calendar weeks, stopping at the next promo
        after = []
        for k in range(1, post_weeks + 1):
            j = e["rows"][-1] + k
            if j >= len(s) or s.loc[j, "on_promo"]:
                break
            after.append(j)
        dip, dip_units = None, 0.0
        win = s.loc[after] if after else s.iloc[0:0]
        if len(win) and not win.units.isna().any():
            dip = metrics.post_promo_dip(win.units.sum(), win.baseline.sum())
            dip_units = float((win.baseline - win.units).clip(lower=0).sum())
        discount = float((rows.base_price - rows.price).mean())
        roi = metrics.promo_roi(rows.incremental.sum(), dip_units, rows.units.sum(), discount,
                                unit_margin, A["promo_fixed_fee"], A["trade_funded_pct"])
        out.append({
            "event": e["event"], "start": e["start"], "weeks": len(rows),
            "depth_pct": float(1 - rows.price.mean() / rows.base_price.mean()),
            "units": float(rows.units.sum()), "baseline": float(rows.baseline.sum()),
            "incremental": float(rows.incremental.sum()),
            "lift_pct": metrics.lift(rows.incremental.sum(), rows.baseline.sum()),
            "post_dip_pct": dip, "dip_weeks_measured": len(win) if dip is not None else 0,
            "competitor_promo_weeks": int(rows.competitor_promo.sum()) if "competitor_promo" in rows else 0,
            **roi,
        })
    return s, pd.DataFrame(out)


def promotions(brand: str = "Maple Hearth", segment: str = "Hamburger Buns",
               market: str = "Northway Grocers - Ontario") -> dict:
    con = connect(read_only=True)
    try:
        series = q("promo_series", con, brand=brand, segment=segment, market=market)
        # unit-weighted list price over the segment's items (Council 2: not a plain average)
        lp = con.execute("""SELECT sum(p.list_price * s.units) / sum(s.units)
                            FROM v_sales s JOIN dim_product p USING (upc)
                            WHERE s.brand = ? AND s.segment = ? AND s.market = ?""",
                         [brand, segment, market]).fetchone()[0] or 0
        cal = q("promo_calendar", con)
    finally:
        con.close()
    s, ev = promo_events(series, lp)
    summary = {}
    if len(ev):
        summary = {"events": int(len(ev)), "avg_lift_pct": float(ev.lift_pct.mean()),
                   "avg_post_dip_pct": float(ev.post_dip_pct.dropna().mean()) if ev.post_dip_pct.notna().any() else None,
                   "total_incremental": float(ev.incremental.sum()),
                   "total_spend": float(ev.spend.sum()),
                   "avg_roi": float((ev.incremental_margin.sum() - ev.spend.sum()) / ev.spend.sum()),
                   "events_paying_back": int((ev.roi > 0).sum()),
                   "median_breakeven_lift": float(ev.breakeven_lift.replace(np.inf, np.nan).median()),
                   "median_breakeven_funded_pct": float(ev.breakeven_funded_pct.median())}
    return {"series": _records(s), "events": _records(ev), "summary": summary,
            "calendar": _records(cal), "market": market,
            "assumptions": {k: A[k] for k in ("gross_margin_pct", "retailer_margin_pct", "promo_fixed_fee",
                                              "trade_funded_pct", "baseline_window_weeks", "post_promo_weeks")}}


# ------------------------------------------------------------------ data quality (B)
def quality() -> dict:
    con = connect(read_only=True)
    try:
        issues = con.execute("SELECT * FROM dq_issues").df()
        streams = con.execute("""
            SELECT banner, region, has_pos_feed,
                   count(*) FILTER (WHERE flag_pos_vs_ship) AS pos_flags,
                   count(*) FILTER (WHERE flag_syn_vs_pos) AS syn_flags,
                   median(pos_to_ship) AS pos_to_ship_norm, median(syn_to_ship) AS syn_to_ship_norm
            FROM recon_weekly GROUP BY ALL ORDER BY 1, 2""").df()
        run = con.execute("SELECT * FROM dq_runs ORDER BY run_at DESC LIMIT 1").df()
        loads = con.execute("SELECT * FROM load_log").df()
    finally:
        con.close()
    note_path = config.RUNS_DIR / "latest_methods.md"
    return {"summary": _records(q("quality_summary")), "issues": _records(issues),
            "streams": _records(streams), "run": _records(run), "loads": _records(loads),
            "methods_note": note_path.read_text() if note_path.exists() else ""}


def recon_stream(banner: str, region: str) -> list[dict]:
    return _records(q("recon_stream", banner=banner, region=region))


# ------------------------------------------------------------------ panel (G)
def panel() -> dict:
    con = connect(read_only=True)
    try:
        sw = con.execute("SELECT * FROM fact_switching ORDER BY from_brand, share_pct DESC").df()
    finally:
        con.close()
    return {"trend": _records(q("panel_trend")), "switching": _records(sw)}


# ------------------------------------------------------------------ opportunity finder (H)
def opportunities(limit: int = 25) -> dict:
    d = q("opportunity_input")
    target = d.groupby("upc").acv.quantile(A["acv_target_percentile"]).rename("target_acv")
    d = d.join(target, on="upc")
    med_vel = d.groupby("upc").velocity.median().rename("median_velocity")
    d = d.join(med_vel, on="upc")
    d["acv_gap"] = (d.target_acv - d.acv).clip(lower=0)
    # conservative: new stores sell at the lower of this market's rate and the item's typical rate
    d["velocity_used"] = np.minimum(d.velocity, d.median_velocity)
    d["price_haircut"] = np.where(d.price_index > 110, 0.75, 1.0)
    d["upside_annual"] = d.acv_gap * d.velocity_used * 52 * d.price_haircut
    def why(r) -> str:
        bits = []
        if r.acv_gap >= 20:
            bits.append(f"stocked in {r.acv:.0f}% ACV vs {r.target_acv:.0f}% in its best markets")
        elif r.acv_gap > 0:
            bits.append(f"moderate distribution gap ({r.acv_gap:.0f} pts)")
        if r.velocity > 1.2 * r.median_velocity:
            bits.append("sells faster than usual where stocked")
        if pd.notna(r.price_index) and r.price_index > 110:
            bits.append(f"priced {r.price_index - 100:.0f}% above competitors, so upside cut by 25%")
        if pd.isna(r.price_index):
            bits.append("no direct competitor item in this segment")
        text = "; ".join(bits)
        return text[:1].upper() + text[1:] + "."

    d["why"] = d.apply(why, axis=1)
    d = d[d.upside_annual > 0].sort_values("upside_annual", ascending=False).head(limit)
    return {"rows": _records(d), "method": (
        f"Target %ACV = the item's {int(A['acv_target_percentile'] * 100)}th percentile %ACV across markets. "
        "Upside = (target - current %ACV) x velocity x 52 weeks, using the lower of this market's velocity and "
        "the item's median velocity. Price index above 110 cuts the estimate by 25%.")}
