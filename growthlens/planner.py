"""Next year's best promotion slots: `make plan` (python -m growthlens.planner) and /api/plan.

For each of our items in each market and each week of the plan year, at discounts of 15% to
35% (the range our history covers):

  expected baseline  recent level (median of the last 8 clean weeks with season, holidays and
                     weather taken out) x that week's season and holiday index, normal weather
  lift at discount d from a response curve fitted on our own past events, per segment:
                     log(1 + lift) = a + b x log(1 - d)
  weeks 2 and 3      keep a share of week 1's lift: fitted on real promotion data by growthlens/frat.py
                     when you have run it, else [Assumption] the lift holds each week
  dip                the measured post-promo shortfall for the segment, on the next week
  switching          the measured own and competitor rates (growthlens/switching.py)

Funding is a transfer: whatever share f we fund, the retailer funds the rest. So the value a
slot creates for both sides together does not depend on f, and a funding share that leaves
both sides ahead exists exactly when that joint value is positive. The plan proposes the
middle of the range, which splits the gain evenly.

Events of 1 to 3 weeks (one fee per event). Rules: at most MAX_PER_YEAR promo weeks per item
and market, at least MIN_GAP weeks between events, and only events where both sides gain.
Greedy by joint value. It also reports this year's events that destroyed value for both sides
together, and per segment the fee per event at which its best slot would break even.
[Assumption] No competitor promotions and normal weather (neither is known in advance).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import statsmodels.api as sm

from . import analytics, calendar, company, config, frat, metrics, seasonal, switching
from .db import connect, load_all_promo_series, model_key, one_at_a_time, promo_series

DEPTHS = [0.15, 0.20, 0.25, 0.30, 0.35]
LENGTHS = [1, 2, 3]            # weeks per event; one fee per event. Week k keeps WEEK_SHARE[k] of the lift
MAX_PER_YEAR = 6
MIN_GAP = 4
MIN_EVENTS = 8                 # fewer clean events than this and no response curve is fitted
_CACHE: dict = {}
_NORMAL: dict = {}         # season and holidays for a year of normal weather; the what-if settings don't change it


def response_curves() -> dict:
    """Per segment: lift vs discount from our single-week events with no other promo around."""
    ev = analytics._portfolio_events(104)
    if ev.empty:
        return {}
    ev = ev[ev.depth_pct > 0.01]                   # no discount recorded: nothing to learn the response from
    ev = ev[(ev.weeks == 1) & (ev.competitor_promo_weeks == 0) & (ev.sibling_promo_weeks == 0) & (ev.lift_pct > -0.9)]
    out = {}
    if len(ev) < MIN_EVENTS or ev.depth_pct.nunique() < 2:
        return {}
    pooled = sm.OLS(np.log1p(ev.lift_pct), sm.add_constant(np.log(1 - ev.depth_pct))).fit()
    for seg, g in ev.groupby("segment"):
        r = sm.OLS(np.log1p(g.lift_pct), sm.add_constant(np.log(1 - g.depth_pct))).fit() if len(g) >= MIN_EVENTS else pooled
        dip = -g.post_dip_pct.dropna().median() if g.post_dip_pct.notna().any() else 0.0
        out[seg] = {"a": float(r.params.iloc[0]), "b": float(r.params.iloc[1]), "events": int(len(g)),
                    "dip_pct": float(max(dip, 0.0)), "depth_seen": [float(g.depth_pct.min()), float(g.depth_pct.max())]}
    return out


def _lift(curve: dict, d: float) -> float:
    return float(np.exp(curve["a"] + curve["b"] * np.log(1 - d)) - 1)


def _candidates(base, curve, price, m_unit, own, comp, p_own, p_comp, a) -> list[dict]:
    """Best (length, depth) for an event starting in each week: the same sums as
    metrics.promo_roi and metrics.retailer_gain at zero funding, on arrays."""
    base = np.asarray(base, float)
    n, r, fee = len(base), a["retailer_margin_pct"], a["promo_fixed_fee"]
    pr = frat.priors()
    share, halo = np.asarray(pr["week_share"], float), pr["halo_per_extra_dollar"]
    best: dict = {}                                                      # per start week, the best so far
    top = np.full(n, -np.inf)
    for length in LENGTHS:
        k = n - length + 1
        if k <= 0:
            continue
        B = np.convolve(base, np.ones(length), "valid")[:k]
        Bw = np.convolve(base, share[:length][::-1], "valid")[:k]          # baseline weighted by each week's share
        nxt = np.r_[base[length:], base[-1]][:k]
        dip = curve["dip_pct"] * nxt
        for d in DEPTHS:
            L = _lift(curve, d)
            inc, disc = Bw * L, d * price
            U = B + inc
            ours = (inc * (1 - own) - dip) * m_unit                         # our margin on net extra units
            cat = (inc - dip) * price * r - inc * own * p_own * r - inc * comp * p_comp * r \
                + halo * inc * (price - disc) * r                           # other aisles (store traffic)
            before_fee = ours + cat - U * disc
            joint = before_fee - fee
            f_us = np.clip((ours - fee) / (disc * U), 0, 1)
            f_ret = np.maximum(1 - cat / (U * disc), 0)
            better = np.flatnonzero(joint > top[:k])
            top[better] = joint[better]
            for i in better.tolist():
                best[i] = {"i": i, "weeks": length, "depth": d, "lift": L, "units": float(U[i]),
                           "incremental": float(inc[i]), "net_incremental": float(inc[i] * (1 - own)),
                           "joint_value": float(joint[i]), "value_before_fee": float(before_fee[i]),
                           "f_retailer": float(f_ret[i]), "f_us": float(f_us[i]), "discount_per_unit": disc,
                           "baseline": float(B[i]), "dip_units": float(dip[i])}
    return [best[i] for i in sorted(best)]


@one_at_a_time
def plan(year: int | None = None, overrides: dict | None = None) -> dict:
    year = year or company.profile()["next_year"]
    a = analytics.assumptions(overrides)
    key = (year, tuple(sorted(a.items())), model_key(), json.dumps(frat.priors()))
    if key in _CACHE:
        return _CACHE[key]
    curves = response_curves()
    weeks = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="W-SAT")
    normal = pd.DataFrame({"region": np.repeat(list(calendar.REGION_SUBDIV), len(weeks)),
                           "week_ending": np.tile(weeks, len(calendar.REGION_SUBDIV)),
                           "temp_anomaly_c": 0.0, "temp_normal_c": 0.0})
    con = connect(read_only=True)
    try:
        combos = con.execute("""SELECT s.brand, s.segment, s.market, sum(p.list_price * s.units) / sum(s.units)
                                FROM v_sales s JOIN dim_product p USING (upc) WHERE s.is_ours GROUP BY ALL ORDER BY 1, 2, 3""").fetchall()
        load_all_promo_series(con)
        series = {(b, s, m): promo_series(b, s, m, con) for b, s, m, _ in combos}
    finally:
        con.close()
    htab = calendar.holidays_table()
    hol_names = htab.groupby(["region", "week_ending"]).holiday.agg(", ".join)
    slots = []
    unit_margin_pct = (1 - a["retailer_margin_pct"]) * a["gross_margin_pct"]
    for brand, seg, market, price in combos:
        s = series[(brand, seg, market)]
        region = market.split(" - ")[-1]
        ix_hist = seasonal.index(seg, region, s.week_ending)
        clean = (~s.on_promo) & (~s.competitor_promo) & (~s.sibling_promo) & s.units.notna()
        clean &= ~metrics.post_promo_mask(s.on_promo.to_numpy(bool), a["post_promo_weeks"])
        recent = (s.units[clean] / ix_hist[clean.to_numpy()]).tail(a["baseline_window_weeks"])
        if len(recent) < 4:
            continue
        level = float(recent.median())
        k = (seg, region, year, model_key())
        if k not in _NORMAL:
            _NORMAL[k] = seasonal.index(seg, region, weeks, weather_df=normal)
        ix = _NORMAL[k]
        base = level * ix
        curve = curves.get(seg)
        if curve is None:
            continue
        own, comp = switching.rates_for(seg)
        sp = switching.measure()["switched_price"].get(seg, {})
        p_own = sp.get("own", price) if np.isfinite(sp.get("own", np.nan)) else price
        p_comp = sp.get("comp", price) if np.isfinite(sp.get("comp", np.nan)) else price
        m_unit = price * unit_margin_pct
        switched = lambda inc: [(inc * own, p_own), (inc * comp, p_comp)]      # noqa: E731
        for c in _candidates(base, curve, price, m_unit, own, comp, p_own, p_comp, a):
            w = weeks[c["i"]]
            row = {"brand": brand, "segment": seg, "market": market, "week_ending": w.date().isoformat(),
                   "holiday": hol_names.get((region, w)), **{k: v for k, v in c.items() if k != "i"}}
            if c["joint_value"] > 0 and c["f_retailer"] <= c["f_us"]:
                f = (c["f_retailer"] + c["f_us"]) / 2
                ours = metrics.promo_roi(c["incremental"], c["dip_units"], c["units"], c["discount_per_unit"],
                                         m_unit, a["promo_fixed_fee"], f, own)
                ret = metrics.retailer_gain(c["incremental"], c["dip_units"], c["units"], c["discount_per_unit"],
                                            price, a["retailer_margin_pct"], f, switched(c["incremental"]),
                                            frat.priors()["halo_per_extra_dollar"])
                row.update(fair_funded_pct=f, our_margin=ours["incremental_margin"] - ours["spend"],
                           retailer_gain=ret["retailer_gain"])
            slots.append(row)
    allc = pd.DataFrame(slots)
    cand = allc[allc.get("fair_funded_pct", pd.Series(dtype=float)).notna()] if "fair_funded_pct" in allc else allc.iloc[0:0]
    chosen = []
    if len(cand):
        for _, g in cand.sort_values("joint_value", ascending=False).groupby(["brand", "segment", "market"]):
            taken: list[tuple[pd.Timestamp, pd.Timestamp]] = []
            used = 0
            for r in g.itertuples():
                start = pd.Timestamp(r.week_ending)
                end = start + pd.Timedelta(weeks=r.weeks - 1)
                gap = pd.Timedelta(weeks=MIN_GAP)
                if used + r.weeks > MAX_PER_YEAR or any(start <= e + gap and end >= s0 - gap for s0, e in taken):
                    continue
                taken.append((start, end))
                used += r.weeks
                chosen.append(r._asdict())
    cols = [c for c in allc.columns] + [c for c in ("fair_funded_pct", "our_margin", "retailer_gain") if c not in allc]
    pl = pd.DataFrame(chosen, columns=["Index", *cols]).drop(columns="Index")   # keeps its columns when empty
    if len(pl):
        pl = pl.sort_values(["week_ending", "joint_value"], ascending=[True, False])
    pf = analytics.promo_portfolio(52, overrides)
    actual = pf["summary"]
    ev = pd.DataFrame(pf["events"])
    ev["joint"] = (ev.incremental_margin - ev.spend) + ev.retailer_gain if len(ev) else pd.Series(dtype=float)
    # the most a market could charge per event for this segment's best slot to still create value
    levers = analytics._records(allc.groupby("segment").agg(
        best_value_before_fee=("value_before_fee", "max"),
        best_depth=("depth", lambda x: float(x.loc[allc.loc[x.index, "value_before_fee"].idxmax()])),
        best_weeks=("weeks", lambda x: int(x.loc[allc.loc[x.index, "value_before_fee"].idxmax()]))).reset_index()
        .rename(columns={"best_value_before_fee": "break_even_fee"}).sort_values("break_even_fee", ascending=False)) \
        if len(allc) else []
    out = {"year": year, "slots": analytics._records(pl) if len(pl) else [],
           "summary": {
               "slots": int(len(pl)),
               "items_markets": int(pl.groupby(["brand", "segment", "market"]).ngroups) if len(pl) else 0,
               "our_margin": float(pl.our_margin.sum()) if len(pl) else 0.0,
               "retailer_gain": float(pl.retailer_gain.sum()) if len(pl) else 0.0,
               "joint_value": float(pl.joint_value.sum()) if len(pl) else 0.0,
               "median_depth": float(pl.depth.median()) if len(pl) else None,
               "by_segment": analytics._records(pl.groupby("segment").agg(
                   slots=("week_ending", "size"), our_margin=("our_margin", "sum"),
                   retailer_gain=("retailer_gain", "sum"), median_depth=("depth", "median")).reset_index()) if len(pl) else [],
               "this_year": {"events": actual.get("events"), "our_net": actual.get("net_after_spend"),
                             "retailer_gain": actual.get("retailer_gain"), "joint_value": float(ev.joint.sum()),
                             "events_destroying_value": int((ev.joint < 0).sum()),
                             "value_destroyed": float(ev.joint[ev.joint < 0].sum())}},
           "note": None if curves else (f"There aren't enough clean promotions of ours in the data to plan from: it takes "
                                        f"at least {MIN_EVENTS} one-week events with a discount and no other promotion "
                                        "around them."),
           "levers": levers,
           "curves": curves,
           "rules": {"depths": DEPTHS, "lengths": LENGTHS, "max_weeks_per_year": MAX_PER_YEAR, "min_gap_weeks": MIN_GAP},
           "promo_priors": frat.priors(),
           "assumptions": analytics._money(a), "defaults": analytics._money(analytics.A)}
    _CACHE.clear()
    _CACHE[key] = out
    return out


if __name__ == "__main__":
    import json
    r = plan()
    print(json.dumps(r["summary"], indent=2, default=float))
    out = config.EXPORT_DIR / f"promo_plan_{r['year']}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(r["slots"]).to_csv(out, index=False)
    print(f"wrote {out}")
