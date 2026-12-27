"""Metric definitions. Pure functions, no database, so each one can be unit-tested
against a hand-calculated fixture (tests/test_metrics.py). METRICS.md documents
each formula with the same worked examples the tests use.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def share(item_sales: float, category_sales: float) -> float:
    """Dollar share = item $ / category $."""
    return item_sales / category_sales if category_sales else float("nan")


def share_change_pts(share_now: float, share_before: float) -> float:
    """Share change in percentage points."""
    return (share_now - share_before) * 100


def yoy(current: float, prior: float) -> float:
    """Year-over-year % change."""
    return current / prior - 1 if prior else float("nan")


def contribution(item_change: float, total_prior: float) -> float:
    """An item's contribution to total % change: its $ change / total prior $."""
    return item_change / total_prior if total_prior else float("nan")


def acv_pct(selling_store_acv: list[float], all_store_acv: list[float]) -> float:
    """%ACV = sum of ACV of stores that sold the item / sum of ACV of all stores x 100."""
    total = sum(all_store_acv)
    return 100 * sum(selling_store_acv) / total if total else float("nan")


def velocity(dollars: float, acv: float, weeks: int = 1) -> float:
    """Sales rate: $ per point of %ACV per week. Separates 'sells well' from 'is widely stocked'."""
    return dollars / acv / weeks if acv else float("nan")


def post_promo_mask(on_promo, weeks: int = 1) -> np.ndarray:
    """True for the `weeks` weeks after each promo ends (stopping early if another promo starts)."""
    p = np.asarray(on_promo, dtype=bool)
    out = np.zeros_like(p)
    for k in range(1, weeks + 1):
        shifted = np.zeros_like(p)
        shifted[k:] = p[:-k] if k < len(p) else False
        out |= shifted
    return out & ~p


def baseline(units, on_promo, window: int = 8, post_weeks: int = 1, exclude=None, index=None,
             trend: bool = False) -> np.ndarray:
    """Rolling baseline: median of the last `window` clean weeks before each week.

    The series must be on a complete weekly calendar (missing weeks as NaN), so
    "the week after" means the next calendar week, not the next row.
    A clean week has data, is not on promo, is not in the `post_weeks` weeks after a
    promo (the dip would drag the baseline down), and is not flagged in `exclude`
    (for example a week when a competitor in the same segment and market was on promo).
    The first weeks, with no history, borrow the median of the first `window` clean weeks.

    `index` (optional, one value per week, about 1 on average) is the season x holiday x
    weather multiplier from growthlens.seasonal. When given, the clean weeks are divided by
    it before the median and the result is multiplied by the index of the week being
    measured, so a long-weekend week is compared with what that week normally sells.
    """
    u = np.asarray(units, dtype=float)
    if index is not None:
        ix = np.asarray(index, dtype=float)
        if trend:
            ix = ix * trend_index(u, on_promo, post_weeks, exclude, index)
        return baseline(u / ix, on_promo, window, post_weeks, exclude) * ix
    p = np.asarray(on_promo, dtype=bool)
    clean = ~p & ~post_promo_mask(p, post_weeks) & ~np.isnan(u)
    if exclude is not None:
        clean &= ~np.asarray(exclude, dtype=bool)
    clean_idx = np.flatnonzero(clean)
    first = np.median(u[clean_idx[:window]]) if len(clean_idx) else np.nan
    # by the number of clean weeks so far: the median of the last `window` of them
    n, v = len(clean_idx), u[clean_idx]
    med = np.full(n + 1, first)
    for j in range(max(3, window // 2), min(window, n + 1)):
        med[j] = np.median(v[:j])
    if n >= window >= 3:                                   # a window under 3 weeks never has enough
        med[window:] = np.median(np.lib.stride_tricks.sliding_window_view(v, window), axis=1)
    return med[np.cumsum(clean) - clean]


def trend_index(units, on_promo, post_weeks: int = 1, exclude=None, index=None) -> np.ndarray:
    """exp(slope x (week - mid)) from a log-linear fit on the clean weeks, after dividing out
    `index`. A trailing median lags a series that is drifting; this removes the drift so the
    baseline doesn't sit above a declining item (or below a growing one). 1s if < 12 clean weeks."""
    u = np.asarray(units, dtype=float)
    ix = np.ones(len(u)) if index is None else np.asarray(index, dtype=float)
    p = np.asarray(on_promo, dtype=bool)
    clean = ~p & ~post_promo_mask(p, post_weeks) & np.isfinite(u) & (u > 0)
    if exclude is not None:
        clean &= ~np.asarray(exclude, dtype=bool)
    t = np.arange(len(u), dtype=float)
    if clean.sum() < 12:
        return np.ones(len(u))
    slope = np.polyfit(t[clean], np.log(u[clean] / ix[clean]), 1)[0]
    return np.exp(slope * (t - t[clean].mean()))


def incremental(actual, base) -> np.ndarray:
    """Incremental units = actual - baseline (counted in promo weeks)."""
    return np.asarray(actual, float) - np.asarray(base, float)


def lift(incremental_units: float, baseline_units: float) -> float:
    """Lift % = incremental / baseline."""
    return incremental_units / baseline_units if baseline_units else float("nan")


def lift_interval(units: float, baseline_units: float, sigma: float, weeks: int = 1,
                  z: float = 1.96, baseline_weeks: int | None = None) -> tuple[float, float]:
    """Rough 95% range for one event's lift, from how much this series normally wanders
    around its baseline (sigma = std of log(actual / baseline) in clean weeks).

    sigma mixes two errors: week-to-week noise, which averages down over a `weeks`-long
    promo, and the baseline's own error, which doesn't (every promo week shares one
    baseline). With a baseline from `baseline_weeks` clean weeks the baseline's share of
    sigma² is about 1 / (n + 1), so the range uses
        s² = sigma² × (n / ((n + 1)·weeks) + 1 / (n + 1)).
    For a one-week promo that is just sigma². Without baseline_weeks the baseline error is
    treated as noise (the older, narrower range). A range, not a formal confidence interval."""
    if not baseline_units or not np.isfinite(sigma):
        return float("nan"), float("nan")
    w = max(weeks, 1)
    if baseline_weeks:
        n = float(baseline_weeks)
        s = sigma * np.sqrt(n / ((n + 1) * w) + 1 / (n + 1))
    else:
        s = sigma / np.sqrt(w)
    return float(units / (baseline_units * np.exp(z * s)) - 1), float(units / (baseline_units * np.exp(-z * s)) - 1)


def range_of_sum(values, lows, highs, z: float = 1.96) -> tuple[float, float]:
    """Range on a total of independent estimates, each given as value and 95% low/high:
    treats (high − low) / 2z as each one's standard error and adds them in quadrature.
    Errors in different events are assumed independent (different weeks, items, markets)."""
    v, lo, hi = (np.asarray(x, float) for x in (values, lows, highs))
    ok = np.isfinite(lo) & np.isfinite(hi)
    se = np.sqrt((((hi[ok] - lo[ok]) / (2 * z)) ** 2).sum())
    total = float(np.nansum(v))
    return total - z * se, total + z * se


def post_promo_dip(actual_after: float, baseline_after: float) -> float:
    """Dip % after a promo = actual / baseline − 1 over the post-promo window (negative = dip)."""
    return actual_after / baseline_after - 1 if baseline_after else float("nan")


def promo_roi(incremental_units: float, dip_units: float, promo_units: float,
              discount_per_unit: float, unit_margin: float, fixed_fee: float,
              funded_pct: float = 1.0, own_switch_rate: float = 0.0) -> dict:
    """Promo ROI and the two break-even answers a finance director asks for.

    spend  = funded_pct × discount per unit × all promo units + fixed fee
             (we pay our share of the discount on every promo unit, including the
             baseline units that would have sold anyway)
    margin = (incremental units × (1 − own switch rate) − dip units) × unit margin
             (the own switch rate is the share of extra units taken from our other items)
    ROI    = (margin − spend) / spend

    breakeven_lift: the lift (incremental / baseline) at which ROI = 0, at this funding.
                    inf if our share of the discount exceeds the unit margin.
    breakeven_funded_pct: the largest share of the discount we could fund and still
                    break even with the lift this event actually got (0 if even
                    zero funding loses money after the fee).
    """
    f, d, m, c = funded_pct, discount_per_unit, unit_margin, own_switch_rate
    base_units = promo_units - incremental_units
    spend = f * d * promo_units + fixed_fee
    gain = (incremental_units * (1 - c) - max(dip_units, 0)) * m
    roi = (gain - spend) / spend if spend else float("nan")
    if base_units > 0 and (1 - c) * m > f * d:
        be_lift = (f * d * base_units + fixed_fee + m * max(dip_units, 0)) / (base_units * ((1 - c) * m - f * d))
    else:
        be_lift = float("inf")
    be_funded = (gain - fixed_fee) / (d * promo_units) if d * promo_units > 0 else float("nan")
    return {"spend": spend, "incremental_margin": gain, "roi": roi,
            "breakeven_lift": be_lift, "breakeven_funded_pct": float(np.clip(be_funded, 0, 1))}


def retailer_gain(incremental_units: float, dip_units: float, promo_units: float, discount_per_unit: float,
                  shelf_price: float, retailer_margin: float, funded_pct: float,
                  switched: list[tuple[float, float]] = (), halo_per_extra_dollar: float = 0.0) -> dict:
    """The retailer's side of one promo: what their whole category gained in margin, less the
    part of the discount they paid.

    gain = (I − D)·p·r − Σ S_j·p_j·r + h·I·(p − d)·r − U·(1 − f)·d
      I, D, U  our incremental, dip and promo units; p our shelf price; r retailer margin
      S_j, p_j units that switched from other items in the category, at their shelf prices
      f        the share of the discount WE fund; the retailer funds the rest
      h        extra spend in the store's other categories per extra dollar of promoted sales
               (store traffic; 0 until real promotion data is fitted, growthlens/frat.py)
    breakeven_funded_pct: the smallest share we must fund for the retailer to break even
    (above 1 = no funding share makes it worth it for them).
    """
    category = (incremental_units - max(dip_units, 0)) * shelf_price * retailer_margin \
        - sum(s * pj * retailer_margin for s, pj in switched) \
        + halo_per_extra_dollar * incremental_units * (shelf_price - discount_per_unit) * retailer_margin
    cost = promo_units * (1 - funded_pct) * discount_per_unit
    be = 1 - category / (promo_units * discount_per_unit) if promo_units * discount_per_unit > 0 else float("nan")
    return {"retailer_category_margin": category, "retailer_discount_cost": cost,
            "retailer_gain": category - cost, "retailer_breakeven_funded_pct": float(max(be, 0.0))}


def log_log_elasticity(df: pd.DataFrame, fixed_effects: str | None = "series") -> dict:
    """Price elasticity by OLS on logs.

    log(units) = a + b_reg * log(base_price) + b_promo * log(price / base_price)
                 + c * on_promo + seasonality + trend + series fixed effects

    b_reg is the regular (shelf) price elasticity; b_promo is the response to temporary
    discounts. Both come with 95 % confidence intervals (Newey-West HAC errors, 4 lags, within series).
    Expects columns: units, price, base_price, on_promo, week_of_year, t, [series].
    """
    import statsmodels.formula.api as smf

    d = df[(df.units > 0) & (df.price > 0) & (df.base_price > 0)].copy()
    d["ln_u"] = np.log(d.units)
    d["ln_base"] = np.log(d.base_price)
    d["ln_disc"] = np.log(d.price / d.base_price)
    d["promo"] = d.on_promo.astype(int)
    d["s1"] = np.sin(2 * np.pi * d.week_of_year / 52)
    d["c1"] = np.cos(2 * np.pi * d.week_of_year / 52)
    d["s2"] = np.sin(4 * np.pi * d.week_of_year / 52)
    d["c2"] = np.cos(4 * np.pi * d.week_of_year / 52)
    rhs = "ln_base + ln_disc + promo + s1 + c1 + s2 + c2 + t"
    if fixed_effects and fixed_effects in d and d[fixed_effects].nunique() > 1:
        rhs += f" + C({fixed_effects})"
    d = d.sort_values([fixed_effects, "t"]) if fixed_effects in d else d.sort_values("t")
    model = smf.ols(f"ln_u ~ {rhs}", data=d)
    if fixed_effects in d:
        # Newey-West (HAC) errors within each series: weekly sales are autocorrelated, and
        # plain HC1 errors would make the interval look tighter than it is (Council 2).
        groups = pd.factorize(d[fixed_effects])[0]
        fit = model.fit(cov_type="hac-panel", cov_kwds={"groups": groups, "maxlags": 4})
    else:
        fit = model.fit(cov_type="HAC", cov_kwds={"maxlags": 4})
    ci = fit.conf_int()
    return {
        "elasticity": float(fit.params["ln_base"]),
        "ci_low": float(ci.loc["ln_base", 0]), "ci_high": float(ci.loc["ln_base", 1]),
        "promo_elasticity": float(fit.params["ln_disc"]),
        "promo_ci_low": float(ci.loc["ln_disc", 0]), "promo_ci_high": float(ci.loc["ln_disc", 1]),
        "n": int(fit.nobs), "r2": float(fit.rsquared),
        "base_price_changes": int(d.groupby(fixed_effects or "t").base_price.nunique().gt(1).sum())
        if fixed_effects in d else None,
    }
