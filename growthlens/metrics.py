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


def baseline(units, on_promo, window: int = 8) -> np.ndarray:
    """Rolling baseline: median of the last `window` clean weeks before each week.

    A clean week is not on promo and not the week right after a promo (the post-promo
    dip would drag the baseline down). The first weeks, with no history, borrow the
    median of the first `window` clean weeks.
    """
    u = np.asarray(units, dtype=float)
    p = np.asarray(on_promo, dtype=bool)
    post = np.zeros_like(p)
    post[1:] = p[:-1] & ~p[1:]
    clean = ~p & ~post
    clean_idx = np.flatnonzero(clean)
    first = np.median(u[clean_idx[:window]]) if len(clean_idx) else np.nan
    out = np.empty_like(u)
    for t in range(len(u)):
        hist = clean_idx[clean_idx < t][-window:]
        out[t] = np.median(u[hist]) if len(hist) >= max(3, window // 2) else first
    return out


def incremental(actual, base) -> np.ndarray:
    """Incremental units = actual - baseline (counted in promo weeks)."""
    return np.asarray(actual, float) - np.asarray(base, float)


def lift(incremental_units: float, baseline_units: float) -> float:
    """Lift % = incremental / baseline."""
    return incremental_units / baseline_units if baseline_units else float("nan")


def post_promo_dip(actual_after: float, baseline_after: float) -> float:
    """Dip % in the week after a promo = actual / baseline - 1 (negative means a dip)."""
    return actual_after / baseline_after - 1 if baseline_after else float("nan")


def promo_roi(incremental_units: float, dip_units: float, promo_units: float,
              discount_per_unit: float, unit_margin: float, fixed_fee: float) -> dict:
    """Promo ROI = (incremental margin - margin lost in the dip - spend) / spend.

    spend = discount per unit x all units sold on promo (we fund the whole discount,
    including on units that would have sold anyway) + the fixed fee.
    """
    spend = discount_per_unit * promo_units + fixed_fee
    gain = incremental_units * unit_margin - max(dip_units, 0) * unit_margin
    return {"spend": spend, "incremental_margin": gain,
            "roi": (gain - spend) / spend if spend else float("nan")}


def log_log_elasticity(df: pd.DataFrame, fixed_effects: str | None = "series") -> dict:
    """Price elasticity by OLS on logs.

    log(units) = a + b_reg * log(base_price) + b_promo * log(price / base_price)
                 + c * on_promo + seasonality + trend + series fixed effects

    b_reg is the regular (shelf) price elasticity; b_promo is the response to temporary
    discounts. Both come with 95 % confidence intervals (HC1 robust errors).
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
    fit = smf.ols(f"ln_u ~ {rhs}", data=d).fit(cov_type="HC1")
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
