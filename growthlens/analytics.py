"""Analysis functions shared by the API and the weekly report.

SQL does the aggregation (sql/analytics/*.sql); Python does what SQL is bad at
(baselines, regression, ranking). Every number the UI or report shows comes from here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import attributes, calendar, company, config, frat, metrics, seasonal, switching, weather
from .db import connect, load_all_promo_series, model_key, one_at_a_time, promo_series, q

A = config.ASSUMPTIONS


def _records(df: pd.DataFrame) -> list[dict]:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    df = df.replace([np.inf, -np.inf], np.nan)
    df = df.astype(object).where(df.notna(), None)
    return df.to_dict(orient="records")


def _num(x) -> float | None:
    """A float JSON can carry: None for missing."""
    return None if x is None or pd.isna(x) or np.isinf(x) else float(x)


def premium_brand() -> str:
    return company.profile()["premium_brand"] or ""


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
            "attributes": attributes.names(),
            "company": company.profile(),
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
        dq_rows = con.execute("SELECT check_name, entity, detail, week_ending FROM dq_issues "
                              "WHERE check_name IN ('feed_level', 'pos_vs_shipments', 'missing_week') "
                              "ORDER BY 1, 2, 4").fetchall()
        names = [b for (b,) in con.execute("SELECT DISTINCT banner FROM dim_market").fetchall()]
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
        "pl_share_l52": _num(k.pl_share_l52),                 # None: no private label in the data
        "pl_share_chg_pts": _num(metrics.share_change_pts(k.pl_share_l52, k.pl_share_p52)),
        "latest_week_dollars": float(k.our_latest),
        "latest_week_yoy": metrics.yoy(k.our_latest, k.our_latest_ya),
        "dq_high": int(dq[dq.severity == "high"].issues.sum()),
        "dq_total": int(dq.issues.sum()),
        "share_basis": "dollar share",
        "our_brands": " + ".join(company.profile()["our_brands"]),
        "do_not_quote": do_not_quote(dq_rows, names),
        "lfl_excluded_market_weeks": int(lfl[0] or 0),
        "lfl_excluded_markets": lfl[1] or "",
    }


def do_not_quote(rows, banners=()) -> list[str]:
    """Plain 'don't quote' lines for sales teams, built from the discrepancy log (Council 3)."""
    import re
    as_written = {b.upper(): b for b in banners}
    out, missing = [], {}
    for check, entity, detail, week in rows:
        if check == "feed_level":
            m = re.search(r"run ([+-]\d+%)", detail)
            out.append(f"{entity} POS, every week: runs {m.group(1) if m else 'off'} against the other feeds "
                       "(stores never in the feed); use syndicated for this market")
        elif check == "pos_vs_shipments":
            m = re.search(r"(\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})", detail)
            span = f"weeks ending {m.group(1)} to {m.group(2)}" if m else "flagged weeks"
            out.append(f"{entity} POS, {span}: stores missing from the feed")
        else:
            missing.setdefault(entity, []).append(str(pd.Timestamp(week).date()))
    for entity, weeks in missing.items():
        src = "POS" if entity.isupper() else "syndicated"
        name = entity
        if entity.isupper():                       # POS streams are logged as "BANNER PROV"
            *banner, prov = entity.split()
            name = " ".join(banner)
            name = f"{as_written.get(name, name.title())} {prov}"
        out.append(f"{name} {src}, week(s) ending {', '.join(weeks)}: no data received")
    return out


def sales(dim: str = "brand", scope: str = "ours", brand: str = "All", attr: str = "All") -> dict:
    """attr = a product tag (growthlens/attributes.py) to filter to; dim = 'attribute' breaks down by tag."""
    au = attributes.sql_filter(attr)
    tu, tn = attributes.pairs() if dim == "attribute" else ([], [])
    return {
        "trend": _records(q("sales_trend", scope=scope, brand=brand, attr_upcs=au)),
        "by": _records(q("sales_by", dim=dim, scope=scope, attr_upcs=au,
                         tag_upcs=tu or [""], tag_names=tn or [""])),
        "dim": dim, "scope": scope, "attr": attr,
        "overlap_note": "A product with several tags counts once under each, so rows can add up to more than "
                        "the total; contribution is measured against the true total." if dim == "attribute" else None,
    }


# ------------------------------------------------------------------ market share (D)
def share(segment: str = "All", region: str = "All", attr: str = "All") -> dict:
    """Dollar share, like-for-like L52 vs P52. "Who took our share" comes from panel
    switching (households that actually moved), not from splitting our loss across
    gainers, which adds up by construction (Council 2 fix 7)."""
    con = connect(read_only=True)
    try:
        au = attributes.sql_filter(attr)
        trend = q("share_trend", con, segment=segment, region=region, attr_upcs=au)
        chg = q("share_change", con, segment=segment, region=region, attr_upcs=au)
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
def pricing(brand: str | None = None, segment: str | None = None) -> dict:
    lead = company.profile()["start"]["price"]
    brand, segment = brand or lead[0], segment or lead[1]
    con = connect(read_only=True)
    try:
        trend = q("price_trend", con, segment=segment)
        gaps = q("price_gaps", con)
        inp = q("elasticity_input", con, brand=brand, segment=segment)
    finally:
        con.close()
    # without a promotion flag, deals and regular prices can't be told apart, so no elasticity
    est = metrics.log_log_elasticity(inp) if len(inp) > 30 and not company.lacks("promotions") else None
    return {"trend": _records(trend), "gaps": _records(gaps), "elasticity": est,
            "margin": price_margin(brand, segment),
            "brand": brand, "segment": segment,
            "method": "The market data has no promotion flag, so the effect of regular price can't be told apart from deals."
                      if company.lacks("promotions") else
                      "OLS on logs, one row per UPC x market x week, with series fixed effects, "
                      "promo terms, two seasonal harmonics and a linear trend. 95% CI from Newey-West (HAC) errors, 4 lags, within each series."}


def price_margin(brand: str, segment: str, change_week: str | None = None) -> dict:
    """Did the price increase pay in margin dollars? (Council 3, finance director.)

    Compares regular (non-promo) weeks in the 26 weeks before and after the list-price change.
    Our net price = shelf price x (1 - retailer margin). Unit cost is held at its pre-increase
    level: cost = pre-increase list price x (1 - retailer margin) x (1 - gross margin).
    Empty when our regular price never went up, or the product list has no price.
    """
    change_week = change_week or company.price_change_week(brand, segment)
    if change_week is None:
        return {}
    con = connect(read_only=True)
    try:
        d = q("price_margin_input", con, brand=brand, segment=segment, change_week=change_week)
        list0 = con.execute("SELECT avg(list_price) FROM dim_product WHERE brand = ? AND segment = ?",
                            [brand, segment]).fetchone()[0]
    finally:
        con.close()
    if d.empty or d.period.nunique() < 2 or list0 is None:
        return {}
    keep = 1 - A["retailer_margin_pct"]
    unit_cost = list0 * keep * (1 - A["gross_margin_pct"])
    d["net"] = d.reg_price * keep
    d["margin"] = d.units * (d.net - unit_cost)
    g = d.groupby("period").agg(weeks=("units", "size"), units=("units", "mean"),
                               reg_price=("reg_price", "mean"), margin=("margin", "mean"))
    b, a = g.loc["before"], g.loc["after"]
    return {"brand": brand, "segment": segment, "change_week": change_week,
            "before": {k: float(v) for k, v in b.items()}, "after": {k: float(v) for k, v in a.items()},
            "price_change_pct": float(a.reg_price / b.reg_price - 1),
            "units_change_pct": float(a.units / b.units - 1),
            "margin_change_pct": float(a.margin / b.margin - 1),
            "margin_change_per_week": float(a.margin - b.margin),
            "method": "Regular (non-promo) weeks, 26 weeks before vs after the change, all markets. Unit cost held at "
                      "its pre-increase level; margin assumptions as in config.py. Not adjusted for category trend "
                      "or seasonality, so it shows direction and size, not a precise effect."}


# ------------------------------------------------------------------ promotions (F)
MONEY_KEYS = ("gross_margin_pct", "retailer_margin_pct", "promo_fixed_fee", "trade_funded_pct")
LIMITS = {"gross_margin_pct": (0.0, 0.9), "retailer_margin_pct": (0.0, 0.6),
          "promo_fixed_fee": (0.0, 20000.0), "trade_funded_pct": (0.0, 1.0)}


def assumptions(overrides: dict | None = None) -> dict:
    """The config assumptions with any on-screen overrides applied (Council 3, finance:
    "let me change the funding share, margin and fee and watch the answer move")."""
    a = dict(A)
    for k, v in (overrides or {}).items():
        if v is None:
            continue
        if k not in LIMITS:
            raise ValueError(f"Unknown assumption: {k}")
        lo, hi = LIMITS[k]
        if not lo <= float(v) <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
        a[k] = float(v)
    return a


def promo_events(series: pd.DataFrame, list_price: float, a: dict | None = None,
                 index=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Baseline, incremental, dip and ROI per promo event for one market's weekly series.

    `series` comes from sql/analytics/promo_series.sql: one row per calendar week, NULL
    units for missing weeks, and a competitor_promo flag. The volume side (baseline, lift,
    dip) does not depend on the money assumptions; add_roi() prices it. `index` is the
    seasonal x holiday x weather multiplier per week (growthlens.seasonal); None = the plain
    rolling median, kept for comparison.
    """
    s, ev = _measure_events(series, list_price, index)
    return s, add_roi(ev, a)


def _measure_events(series: pd.DataFrame, list_price: float, index=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """promo_events before the money."""
    s = series.reset_index(drop=True).copy()
    s["units"] = s.units.astype(float)
    post_weeks = A["post_promo_weeks"]
    exclude = s.competitor_promo.astype(bool) if "competitor_promo" in s else None
    if exclude is not None and "sibling_promo" in s:
        exclude = exclude | s.sibling_promo.astype(bool)
    s["season_index"] = np.asarray(index, float) if index is not None else 1.0
    s["baseline"] = metrics.baseline(s.units, s.on_promo, A["baseline_window_weeks"], post_weeks, exclude,
                                     index=index, trend=A["baseline_trend"])
    s["incremental"] = np.where(s.on_promo, metrics.incremental(s.units, s.baseline), 0.0)
    # how noisy is this series around its baseline in clean weeks? (gives each lift an error bar)
    clean = (~s.on_promo.astype(bool)) & s.units.notna() & s.baseline.notna() & (s.units > 0)
    if exclude is not None:
        clean &= ~exclude
    resid = np.log(s.units[clean] / s.baseline[clean])
    sigma = float(resid.std()) if len(resid) > 8 else float("nan")
    on, units, base = s.on_promo.to_numpy(bool), s.units.to_numpy(float), s.baseline.to_numpy(float)
    price, base_price = s.price.to_numpy(float), s.base_price.to_numpy(float)
    season, n = s.season_index.to_numpy(float), len(s)
    rivals = s.competitor_promo.to_numpy(bool) if "competitor_promo" in s else np.zeros(n, bool)
    siblings = s.sibling_promo.to_numpy(bool) if "sibling_promo" in s else np.zeros(n, bool)
    starts = np.flatnonzero(on & ~np.r_[False, on[:-1]])
    ends = np.flatnonzero(on & ~np.r_[on[1:], False]) + 1
    out = []
    for k, (i, j) in enumerate(zip(starts, ends), 1):
        if np.isnan(units[i:j]).any():
            continue                                     # a promo week with no data can't be measured
        # dip window: the next `post_weeks` calendar weeks, stopping at the next promo
        stop = j
        while stop < min(j + post_weeks, n) and not on[stop]:
            stop += 1
        dip, dip_units = None, 0.0
        if stop > j and not np.isnan(units[j:stop]).any():
            dip = metrics.post_promo_dip(float(units[j:stop].sum()), float(np.nansum(base[j:stop])))
            dip_units = float(np.nansum(np.maximum(base[j:stop] - units[j:stop], 0)))
        b, u = float(np.nansum(base[i:j])), float(units[i:j].sum())
        lo, hi = metrics.lift_interval(u, b, sigma, j - i, baseline_weeks=A["baseline_window_weeks"])
        out.append({
            "event": k, "start": s.week_ending.iloc[i], "weeks": int(j - i),
            "depth_pct": float(1 - _mean(price[i:j]) / _mean(base_price[i:j])),
            "season_index": _mean(season[i:j]),
            "units": u, "baseline": b, "incremental": u - b,
            "lift_pct": metrics.lift(u - b, b), "lift_low": lo, "lift_high": hi,
            "post_dip_pct": dip, "dip_units": dip_units, "dip_weeks_measured": int(stop - j) if dip is not None else 0,
            "competitor_promo_weeks": int(rivals[i:j].sum()), "sibling_promo_weeks": int(siblings[i:j].sum()),
            "discount_per_unit": _mean(base_price[i:j] - price[i:j]), "list_price": float(list_price),
        })
    return s, pd.DataFrame(out)


def _mean(x: np.ndarray) -> float:
    """Mean of the values there are; NaN when there are none (a week with no units has no price)."""
    x = x[~np.isnan(x)]
    return float(x.mean()) if len(x) else float("nan")


def _season_index(segment: str, market: str, series: pd.DataFrame, seasonal_on: bool = True):
    """Season x holidays x weather, times regular price and distribution moves, per week."""
    if not seasonal_on:
        return None
    return seasonal.series_index(segment, market.split(" - ")[-1], series)


def add_switching(ev: pd.DataFrame, segment: str) -> pd.DataFrame:
    """Attach the pooled switching rates for one segment (growthlens.switching)."""
    if ev.empty:
        return ev
    own, comp = switching.rates_for(segment)
    price = switching.measure()["switched_price"].get(segment, {})
    return ev.assign(own_switch_rate=own, comp_switch_rate=comp,
                     own_switch_price=price.get("own", np.nan), comp_switch_price=price.get("comp", np.nan))


def add_roi(ev: pd.DataFrame, a: dict | None = None) -> pd.DataFrame:
    """Price each event under the money assumptions: our spend, margin, ROI and break-even values
    on extra units net of what came from our other items; and the retailer's side."""
    if ev.empty:
        return ev
    a = a or A
    ev = ev.copy()
    for col in ("own_switch_rate", "comp_switch_rate"):
        if col not in ev:
            ev[col] = 0.0
    for col in ("own_switch_price", "comp_switch_price"):
        if col not in ev:
            ev[col] = ev.list_price
        ev[col] = ev[col].fillna(ev.list_price)
    unit_margin = ev.list_price * (1 - a["retailer_margin_pct"]) * a["gross_margin_pct"]
    halo = frat.priors()["halo_per_extra_dollar"]          # store traffic; 0 until promo data is fitted

    def price(inc):
        """Our and the retailer's money for each event if its extra units were `inc`."""
        ours = [metrics.promo_roi(i, r.dip_units, r.units, r.discount_per_unit, m,
                                  a["promo_fixed_fee"], a["trade_funded_pct"], r.own_switch_rate)
                for i, r, m in zip(inc, ev.itertuples(), unit_margin)]
        theirs = [metrics.retailer_gain(i, r.dip_units, r.units, r.discount_per_unit, r.list_price,
                                        a["retailer_margin_pct"], a["trade_funded_pct"],
                                        [(i * r.own_switch_rate, r.own_switch_price),
                                         (i * r.comp_switch_rate, r.comp_switch_price)], halo)
                  for i, r in zip(inc, ev.itertuples())]
        return ours, theirs

    rois, ret = price(ev.incremental)
    for k in ("spend", "incremental_margin", "roi", "breakeven_lift", "breakeven_funded_pct"):
        ev[k] = [r[k] for r in rois]
    ev["net_incremental"] = ev.incremental * (1 - ev.own_switch_rate)
    ev["net_lift_pct"] = ev.net_incremental / ev.baseline
    ev["category_incremental"] = ev.incremental * (1 - ev.own_switch_rate - ev.comp_switch_rate)
    for k in ("retailer_gain", "retailer_breakeven_funded_pct"):
        ev[k] = [r[k] for r in ret]
    ev["our_net"] = ev.incremental_margin - ev.spend
    ev["joint_value"] = ev.our_net + ev.retailer_gain
    # ranges: the same money at the low and high end of each event's lift range
    if {"lift_low", "lift_high"} <= set(ev.columns):
        ends = {}
        for end in ("low", "high"):
            o, t = price((ev[f"lift_{end}"] * ev.baseline).to_numpy())
            ends[end] = (np.array([r["incremental_margin"] - r["spend"] for r in o]),
                         np.array([r["roi"] for r in o]), np.array([r["retailer_gain"] for r in t]))
        for j, k in enumerate(("our_net", "roi", "retailer_gain")):
            a_, b_ = ends["low"][j], ends["high"][j]
            ev[f"{k}_low"], ev[f"{k}_high"] = np.fmin(a_, b_), np.fmax(a_, b_)
        jl, jh = ends["low"][0] + ends["low"][2], ends["high"][0] + ends["high"][2]
        ev["joint_value_low"], ev["joint_value_high"] = np.fmin(jl, jh), np.fmax(jl, jh)
        # shared baseline error (see _ranges): money per extra unit x baseline x the band
        span = ((ev.lift_high - ev.lift_low) * ev.baseline).replace(0, np.nan)
        for k in ("our_net", "retailer_gain", "joint_value"):
            ev[f"{k}_shared"] = ((ev[f"{k}_high"] - ev[f"{k}_low"]) / span * ev.baseline
                                 * config.BASELINE_BIAS["band"]).fillna(0.0)
    # both sides come out ahead for any funding share between the retailer's floor and our ceiling
    ev["win_win"] = ev.retailer_breakeven_funded_pct <= ev.breakeven_funded_pct
    ev["fair_funded_pct"] = np.where(ev.win_win, (ev.retailer_breakeven_funded_pct + ev.breakeven_funded_pct) / 2, np.nan)
    # what our share of the discount would cost if each event were funded at its break-even share
    ev["spend_saving_at_breakeven"] = (np.clip(a["trade_funded_pct"] - ev.breakeven_funded_pct, 0, None)
                                       * ev.discount_per_unit * ev.units)
    return ev


def _ranges(ev: pd.DataFrame) -> dict:
    """Rough 95% ranges on the totals, and how many events could pay back at the top of their lift
    range (so a loss isn't read as certain when the lift is noisy).

    Two parts, added in quadrature. Noise: each event's own range, independent across events.
    Shared: a baseline error common to every series (config.BASELINE_BIAS, measured by make tune on
    held-out weeks) moves every event the same way, so it adds up across events instead of
    cancelling. A baseline too high by a share e takes e x baseline units off each event's extra
    units; each total moves by its slope per extra unit times that."""
    if "our_net_low" not in ev:
        return {}
    out = {"events_could_pay_back": int((ev.roi_high > 0).sum()),
           "events_losing_even_at_high_lift": int((ev.roi_high <= 0).sum()),
           "shared_baseline_band": float(config.BASELINE_BIAS["band"])}
    for k, col in (("net_after_spend", "our_net"), ("retailer_gain", "retailer_gain"), ("joint_value", "joint_value")):
        lo, hi = metrics.range_of_sum(ev[col], ev[f"{col}_low"], ev[f"{col}_high"])
        total = float(ev[col].sum())
        noise = (hi - lo) / 2
        shared = float(ev[f"{col}_shared"].sum())                        # adds up: same sign everywhere
        half = float(np.hypot(noise, shared))
        out[f"{k}_low"], out[f"{k}_high"] = total - half, total + half
        out[f"{k}_noise_only"] = noise
        out[f"{k}_shared_bias"] = shared
    out["joint_value"] = float(ev.joint_value.sum())
    return out


def _money(a: dict) -> dict:
    return {k: a[k] for k in MONEY_KEYS}


def promotions(brand: str | None = None, segment: str | None = None, market: str | None = None,
               overrides: dict | None = None, seasonal_on: bool = True) -> dict:
    lead = company.profile()["start"]["promo"]
    brand, segment, market = brand or lead[0], segment or lead[1], market or lead[2]
    a = assumptions(overrides)
    con = connect(read_only=True)
    try:
        series = promo_series(brand, segment, market, con)
        # unit-weighted list price over the segment's items (Council 2: not a plain average)
        lp = con.execute("""SELECT sum(p.list_price * s.units) / sum(s.units)
                            FROM v_sales s JOIN dim_product p USING (upc)
                            WHERE s.brand = ? AND s.segment = ? AND s.market = ?""",
                         [brand, segment, market]).fetchone()[0] or 0
        cal = q("promo_calendar", con)
        hol = dict(con.execute("SELECT week_ending, holidays FROM v_region_week WHERE region = ? AND holidays IS NOT NULL",
                               [market.split(" - ")[-1]]).fetchall())
    finally:
        con.close()
    s, ev = promo_events(series, lp, None, _season_index(segment, market, series, seasonal_on))
    ev = add_roi(add_switching(ev, segment), a)
    if len(ev):
        ev["holiday"] = [hol.get(pd.Timestamp(x).date()) for x in ev.start]
    summary = {}
    if len(ev):
        summary = {"events": int(len(ev)), "avg_lift_pct": float(ev.lift_pct.mean()),
                   "avg_post_dip_pct": float(ev.post_dip_pct.dropna().mean()) if ev.post_dip_pct.notna().any() else None,
                   "total_incremental": float(ev.incremental.sum()),
                   "total_spend": float(ev.spend.sum()),
                   "avg_roi": _num((ev.incremental_margin.sum() - ev.spend.sum()) / (ev.spend.sum() or np.nan)),
                   "events_paying_back": int((ev.roi > 0).sum()),
                   "median_breakeven_lift": _num(ev.breakeven_lift.replace(np.inf, np.nan).median()),
                   "median_breakeven_funded_pct": float(ev.breakeven_funded_pct.median()),
                   "own_switch_rate": float(ev.own_switch_rate.iloc[0]),
                   "comp_switch_rate": float(ev.comp_switch_rate.iloc[0]),
                   "retailer_gain": float(ev.retailer_gain.sum()),
                   "win_win_events": int(ev.win_win.sum()),
                   **_ranges(ev)}
    summary["scope"] = f"{brand} {segment}, {market}, all events in 2 years"
    summary["baseline_method"] = (f"seasonal: median of the last {A['baseline_window_weeks']} clean weeks after taking out season, holidays, "
                                  "weather, regular price and distribution, then put back for the promo week"
                                  if seasonal_on else
                                  f"plain: median of the last {A['baseline_window_weeks']} clean weeks")
    return {"series": _records(s), "events": _records(ev), "summary": summary,
            "calendar": _records(cal), "market": market,
            "assumptions": {**_money(a), "baseline_window_weeks": A["baseline_window_weeks"],
                            "post_promo_weeks": A["post_promo_weeks"]},
            "defaults": _money(A)}


_PORTFOLIO_CACHE: dict = {}


def _portfolio_events(weeks: int, seasonal_on: bool = True) -> pd.DataFrame:
    ev = _all_events(seasonal_on)
    if ev.empty:
        return ev
    latest = pd.Timestamp(company.profile()["latest_week"])
    return ev[pd.to_datetime(ev.start) > latest - pd.Timedelta(weeks=weeks)].reset_index(drop=True)


@one_at_a_time
def _all_events(seasonal_on: bool = True) -> pd.DataFrame:
    """Volume side of every promo event for our items in every market (slow: ~4 s), cached
    per model build. Money assumptions are applied afterwards, so what-ifs are instant."""
    key = (model_key(), A["baseline_window_weeks"], A["post_promo_weeks"], A["baseline_trend"],
           config.SEASONAL["fourier_k"], config.SEASONAL["warm_normal_c"], seasonal_on)
    if key in _PORTFOLIO_CACHE:
        return _PORTFOLIO_CACHE[key]
    con = connect(read_only=True)
    try:
        lp = con.execute("SELECT s.brand, s.segment, s.market, sum(p.list_price * s.units) / sum(s.units) "
                         "FROM v_sales s JOIN dim_product p USING (upc) WHERE s.is_ours GROUP BY ALL ORDER BY 1, 2, 3").fetchall()
        load_all_promo_series(con)
        frames = []
        for brand, seg, market, price in lp:
            ser = promo_series(brand, seg, market, con)
            _, ev = _measure_events(ser, price, _season_index(seg, market, ser, seasonal_on))
            if ev.empty:
                continue
            frames.append(ev.assign(brand=brand, segment=seg, market=market))
    finally:
        con.close()
    ev = pd.DataFrame()
    if frames:                                             # the money for all of them in one go
        ev = add_roi(pd.concat(frames, ignore_index=True))
        ev = pd.concat([add_switching(g, seg) for seg, g in ev.groupby("segment", sort=False)]).sort_index()
    if len(_PORTFOLIO_CACHE) > 4:
        _PORTFOLIO_CACHE.clear()
    _PORTFOLIO_CACHE[key] = ev
    return ev


def _pnl(ev: pd.DataFrame, by: str) -> list[dict]:
    g = ev.groupby(by).agg(events=("event", "size"), paying_back=("roi", lambda r: int((r > 0).sum())),
                           spend=("spend", "sum"), incremental_margin=("incremental_margin", "sum"),
                           saving_at_breakeven=("spend_saving_at_breakeven", "sum"),
                           retailer_gain=("retailer_gain", "sum"), win_win=("win_win", "sum")).reset_index()
    g["net"] = g.incremental_margin - g.spend
    return _records(g.sort_values("net"))


def _tag_pairs(attr: str) -> set[tuple[str, str]]:
    """(brand, segment) of our products carrying a tag. Our promotions are measured per brand and
    segment, and each of our brands has one item per segment, so this maps a tag onto them."""
    con = connect(read_only=True)
    try:
        rows = con.execute("SELECT DISTINCT brand, segment FROM dim_product WHERE is_ours AND list_contains(?, upc)",
                           [attributes.members(attr)]).fetchall()
    finally:
        con.close()
    return set(rows)


def promo_portfolio(weeks: int = 52, overrides: dict | None = None, attr: str = "All") -> dict:
    """Every promo event for our items in every market in the latest `weeks` weeks, with the
    portfolio totals and a trade-spend P&L by segment and market. This is the one promo
    figure the overview, report and docs quote (Council 3)."""
    a = assumptions(overrides)
    ev = add_roi(_portfolio_events(weeks), a)
    if attr != "All" and len(ev):
        keep = _tag_pairs(attr)
        ev = ev[[(b, s) in keep for b, s in zip(ev.brand, ev.segment)]].reset_index(drop=True)
    summary, pnl = {}, {}
    if len(ev):
        be = ev.breakeven_lift.replace(np.inf, np.nan)
        summary = {"scope": (f"All our items in all markets, latest {weeks} weeks" if attr == "All" else
                             f"Our items tagged {attr}, all markets, latest {weeks} weeks"), "events": int(len(ev)),
                   "events_paying_back": int((ev.roi > 0).sum()),
                   "median_lift_pct": float(ev.lift_pct.median()),
                   "median_breakeven_lift": _num(be.median()),
                   "median_breakeven_funded_pct": float(ev.breakeven_funded_pct.median()),
                   "total_spend": float(ev.spend.sum()),
                   "total_incremental_margin": float(ev.incremental_margin.sum()),
                   "net_after_spend": float(ev.incremental_margin.sum() - ev.spend.sum()),
                   "saving_at_breakeven": float(ev.spend_saving_at_breakeven.sum()),
                   "median_net_lift_pct": float(ev.net_lift_pct.median()),
                   "own_units_lost": float((ev.incremental - ev.net_incremental).sum()),
                   "retailer_gain": float(ev.retailer_gain.sum()),
                   "retailer_events_gaining": int((ev.retailer_gain > 0).sum()),
                   "win_win_events": int(ev.win_win.sum()),
                   "funded_pct": a["trade_funded_pct"],
                   **_ranges(ev)}
        pnl = {"by_segment": _pnl(ev, "segment"), "by_market": _pnl(ev, "market")}
    return {"summary": summary, "pnl": pnl, "events": _records(ev), "attr": attr,
            "assumptions": _money(a), "defaults": _money(A)}


# ------------------------------------------------------------------ data quality (B)
def quality() -> dict:
    con = connect(read_only=True)
    try:
        issues = con.execute("SELECT * FROM dq_issues").df()
        streams = con.execute("""
            SELECT banner, region, has_pos_feed,
                   count(*) FILTER (WHERE flag_pos_vs_ship) AS pos_flags,
                   count(*) FILTER (WHERE flag_syn_vs_pos) AS syn_flags,
                   -- a week flagged by both checks is one flagged week (Council 3: table said 10, log said 5)
                   count(*) FILTER (WHERE flag_pos_vs_ship OR flag_syn_vs_pos) AS flagged_weeks,
                   median(pos_to_ship) AS pos_to_ship_norm, median(syn_to_ship) AS syn_to_ship_norm
            FROM recon_weekly GROUP BY ALL ORDER BY 1, 2""").df()
        run = con.execute("SELECT * FROM dq_runs ORDER BY run_at DESC LIMIT 1").df()
        loads = con.execute("SELECT * FROM load_log").df()
    finally:
        con.close()
    from . import feeds, register
    issues = register.with_status(issues)                  # somebody may have acknowledged one since
    note_path = config.RUNS_DIR / f"{run.run_id[0]}_methods.md"
    return {"summary": _records(q("quality_summary")), "issues": _records(issues),
            "streams": _records(streams), "run": _records(run), "loads": _records(loads),
            "feeds": feeds.status(loads), "register": register.counts(), "resolved": register.resolved(),
            "as_of": str(feeds.as_of()),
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
    # Council 3 (finance): gross retail sales are not money we keep. Our year-1 net margin =
    # retail upside x our net share (1 - retailer margin) x gross margin - one-time listing fee.
    d["margin_upside_annual"] = d.upside_annual * (1 - A["retailer_margin_pct"]) * A["gross_margin_pct"]
    d["year1_net_margin"] = d.margin_upside_annual - A["listing_fee_per_item_market"]
    d = d[d.upside_annual > 0].sort_values("year1_net_margin", ascending=False).head(limit)
    return {"rows": _records(d), "method": (
        f"Target %ACV = the item's {int(A['acv_target_percentile'] * 100)}th percentile %ACV across markets. "
        "Upside = (target - current %ACV) x velocity x 52 weeks, using the lower of this market's velocity and "
        "the item's median velocity. Price index above 110 cuts the estimate by 25%. "
        f"Year-1 net margin = that retail upside x {1 - A['retailer_margin_pct']:.0%} (our share after the retailer's margin) "
        f"x {A['gross_margin_pct']:.0%} gross margin - a ${A['listing_fee_per_item_market']:,.0f} one-time listing fee. "
        "Ranked by year-1 net margin.")}


# ------------------------------------------------------------------ sales and growth views (Council 3)
def premium() -> dict:
    """Our premium brand, by segment and region."""
    brand = premium_brand()
    if not brand:
        raise company.NeedsData('No premium brand is set. Add "premium_brand" to company.json to use this page')
    d = q("premium", brand=brand)
    by_seg = d.groupby("segment").agg(l52=("l52", "first"), yoy=("yoy", "first")).reset_index()
    acv = d.pivot_table(index="segment", columns="region", values="acv").reset_index()
    return {"brand": brand, "segments": _records(by_seg), "acv_by_region": _records(acv),
            "regions": [c for c in acv.columns if c != "segment"]}


def talking_points() -> dict:
    """What a sales account manager can say to each retailer this week, in plain sentences."""
    sc = q("banner_scorecard", premium=premium_brand())
    opps = pd.DataFrame(opportunities(100)["rows"])
    pf = pd.DataFrame(promo_portfolio(52)["events"])
    dnq = overview()["do_not_quote"]
    out = []
    for r in sc.itertuples():
        pts = [f"Our sales here were {money(r.our_l52)} in the latest 52 weeks, {r.our_yoy * 100:+.1f}% on the year before; "
               f"our dollar share is {r.our_share * 100:.1f}% ({r.our_share_chg_pts:+.1f} pts)."]
        if r.pl_share_chg_pts > 0.5:
            pts.append(f"Private label gained {r.pl_share_chg_pts:.1f} pts here.")
        if pd.notna(r.premium_yoy) and r.premium_yoy > 0:
            pts.append(f"{premium_brand()} (premium) grew {r.premium_yoy * 100:+.0f}% here: lead with it.")
        o = opps[(opps.banner == r.banner) & (opps.year1_net_margin > 0)] if len(opps) else opps
        if len(o):
            top = o.iloc[0]
            pts.append(f"Ask: list {top.description} in {top.region} (in stores doing {top.acv:.0f}% of sales vs "
                       f"{top.target_acv:.0f}% where it does best), about {money(top.upside_annual)} a year in sales for you.")
        e = pf[pf.market.str.startswith(r.banner + " - ")] if len(pf) else pf
        if len(e):
            pts.append(f"Promotions here: {len(e)} events in 52 weeks, {int((e.roi > 0).sum())} paid back for us. "
                       f"Ask for more retailer funding: at the lift they get, we break even funding about "
                       f"{e.breakeven_funded_pct.median() * 100:.0f}% of the discount.")
        warn = [x for x in dnq if x.lower().startswith(r.banner.lower())]
        out.append({"banner": r.banner, "points": pts, "do_not_quote": warn,
                    "our_l52": float(r.our_l52), "our_yoy": float(r.our_yoy), "our_share": float(r.our_share)})
    return {"banners": out, "note": "Built from the same numbers as the rest of the app"
                                    + ("; synthetic demo data." if config.IS_DEMO else ".")}


def money(x: float) -> str:
    return f"${x / 1e6:.2f}M" if abs(x) >= 1e6 else f"${x / 1e3:,.0f}K" if abs(x) >= 1e4 else f"${x:,.0f}"


# ------------------------------------------------------------------ calendar, weather and drivers
def _our_segments() -> list[str]:
    con = connect(read_only=True)
    try:
        return [r[0] for r in con.execute("SELECT DISTINCT segment FROM dim_product WHERE is_ours ORDER BY 1").fetchall()]
    finally:
        con.close()


def planning_calendar(region: str | None = None, year: int | None = None) -> dict:
    """Holiday weeks for one region and year, with the expected effect on each of our segments:
    fitted on our own sales, or the M5 prior where our history is too thin. Any year 2024-2035."""
    region = region or company.profile()["start"]["region"]
    year = year or company.profile()["next_year"]
    t = calendar.holidays_table()
    t = t[(t.region == region) & (t.week_ending.dt.year == year)]
    segs = _our_segments()
    models = {s: seasonal.fit(s) for s in segs}
    rows = []
    for (we, group), g in t.groupby(["week_ending", "holiday_group"], sort=True):
        effects = {s: models[s]["holidays"][group]["multiplier"] - 1 for s in segs}
        best = max(effects, key=effects.get)
        worst = min(effects, key=effects.get)
        if effects[best] >= 0.08:
            tip = f"Plan {best} support for this week: it sells {effects[best] * 100:+.0f}% on this holiday."
        elif effects[worst] <= -0.06:
            tip = f"Expect lower sales (e.g. {worst} {effects[worst] * 100:+.0f}%); don't read it as a lost promo."
        else:
            tip = "Little effect on our segments."
        rows.append({"week_ending": we.date().isoformat(), "holidays": ", ".join(g.holiday), "group": group,
                     "label": calendar.GROUP_LABEL[group], "kind": g.kind.iloc[0],
                     "dates": ", ".join(d.strftime("%a %b %d") for d in g.holiday_date),
                     "effects": effects, "tip": tip,
                     "source": models[segs[0]]["holidays"][group]["source"]})
    return {"region": region, "year": year, "segments": segs, "weeks": rows,
            "regions": list(calendar.REGION_SUBDIV), "years": list(range(2025, 2036)),
            "note": ("Statutory holidays from the `holidays` package for "
                     f"{calendar.REGION_SUBDIV[region]}, standing in for {region}; retail events computed. "
                     "Each holiday is placed in the week people shop for it. Effects come from our own sales "
                     "(2 years) by holiday group; future years assume the same effect.")}


def weather_view(weeks: int = 13, segment: str | None = None) -> dict:
    """Recent weeks vs normal per region, what that did to one segment (buns in the demo), and the live forecast."""
    segment = segment or company.profile()["start"]["segment"]
    con = connect(read_only=True)
    try:
        latest = con.execute("SELECT max(week_ending) FROM dim_week").fetchone()[0]
        wx = con.execute("SELECT * FROM fact_weather").df()
    finally:
        con.close()
    bm = seasonal.fit(segment)
    per_degree = bm["weather_per_degree"]
    source = wx.source.iloc[0] if len(wx) else "none"
    wx["week_ending"] = pd.to_datetime(wx.week_ending)
    recent = wx[(wx.week_ending <= pd.Timestamp(latest)) &
                (wx.week_ending > pd.Timestamp(latest) - pd.Timedelta(weeks=weeks))].copy()
    warm = recent.temp_normal_c >= bm["warm_c"]
    recent["effect"] = np.where(warm, (1 + per_degree["effect"]) ** recent.temp_anomaly_c - 1, 0.0)
    out = {"source": source, "synthetic": source.startswith("SYNTHETIC"), "latest_week": str(latest),
           "segment": segment, "per_degree": per_degree, "recent": _records(recent.sort_values(["region", "week_ending"])
                                                       [["region", "week_ending", "temp_c", "temp_normal_c",
                                                         "temp_anomaly_c", "precip_mm", "effect"]])}
    f = weather.forecast()
    if f["available"]:
        d = f["daily"]
        d["date"] = pd.to_datetime(d.date)
        d = (d.assign(t=d.temp_c * d.weight).groupby(["region", "date"])
             .agg(temp_c=("t", "sum"), w=("weight", "sum"), precip_mm=("precip_mm", "mean")).reset_index())
        d["temp_c"] /= d.w
        d["week_ending"] = d.date + pd.to_timedelta((5 - d.date.dt.weekday) % 7, unit="D")
        fw = d.groupby(["region", "week_ending"]).agg(temp_c=("temp_c", "mean"), precip_mm=("precip_mm", "sum"),
                                                     days=("date", "size")).reset_index()
        normal = wx.assign(woy=wx.week_ending.dt.isocalendar().week.astype(int)).groupby(["region", "woy"]).temp_normal_c.mean()
        fw["temp_normal_c"] = [normal.get((r, int(w.isocalendar().week)), np.nan) for r, w in zip(fw.region, fw.week_ending)]
        fw["temp_anomaly_c"] = fw.temp_c - fw.temp_normal_c
        warm = fw.temp_normal_c >= bm["warm_c"]
        fw["effect"] = np.where(warm, (1 + per_degree["effect"]) ** fw.temp_anomaly_c - 1, 0.0)
        out["forecast"] = {"available": True, "source": f["source"], "weeks": _records(fw)}
    else:
        out["forecast"] = {"available": False, "reason": f["reason"]}
    return out


def drivers(segment: str | None = None) -> dict:
    """What moves this segment when nothing is on promo: the fitted season, holidays and weather."""
    segment = segment or company.profile()["start"]["segment"]
    m = seasonal.fit(segment)
    weeks = pd.date_range(f"{company.profile()['next_year']}-01-01", periods=52, freq="W-SAT")
    curve = seasonal.season_curve(m, weeks)
    hol = sorted(({"group": g, **h} for g, h in m["holidays"].items()), key=lambda r: -r["multiplier"])
    return {"segment": segment, "segments": _our_segments(),
            "season": [{"week_ending": w.date().isoformat(), "index": float(v)} for w, v in zip(weeks, curve)],
            "holidays": hol, "weather_per_degree": m["weather_per_degree"],
            "price_elasticity": _num(m["price_elasticity"]), "other_promo_effect": m["other_promo_effect"],
            "n_weeks": m["n_weeks"], "r2_within": m["r2_within"],
            "method": (f"Fitted on every brand's clean weeks (no promo, not the {A['post_promo_weeks']} week(s) after one) "
                       "in all markets: log units on a level and trend per item and market, "
                       f"a yearly season ({config.SEASONAL['fourier_k']} Fourier pairs), "
                       "holiday-week dummies, temperature vs normal in warm weeks, log regular price, log %ACV and "
                       "the number of other brands on promo. Errors clustered by week. "
                       "M5 prior = the US counterpart's effect on Walmart food (docs/M5_CALIBRATION.md).")}
