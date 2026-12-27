"""What moves sales when nothing is on promotion: season, holidays and weather.

One model per segment, fitted on every brand's clean weeks (not on promo, not in the two
weeks after one) in every market:

    log(units) = series level and trend            (removed within each item x market)
               + yearly season                     (3 Fourier pairs on the day of the year)
               + holiday-week effects              (one per holiday group, from the calendar)
               + temperature vs normal, warm season (per °C, weeks with a normal of 12 °C or more)
               + log regular price, log %ACV       (so price moves and listings don't leak in)
               + other brands on promo that week   (switching away from us)

Errors are clustered by week (every series shares a week's shocks). The fitted season,
holiday and weather parts give a multiplicative index per segment, region and week that the
promo baseline divides out before taking its median, then multiplies back in for the week
being measured. That is the fix for "a long-weekend promo is measured against ordinary weeks".
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from . import calendar, config
from .db import connect, model_key

MIN_OCCURRENCES = 3            # holiday groups seen fewer times (region x year) fall back to the M5 prior

_CACHE: dict = {}
_INDEX: dict = {}
_WEATHER: dict = {}

_SQL = """
WITH s AS (
  SELECT upc, market, region, segment, week_ending, units, base_price, acv, on_promo,
         bool_or(on_promo) OVER (PARTITION BY upc, market ORDER BY week_ending
                                 ROWS BETWEEN 2 PRECEDING AND 1 PRECEDING) AS post_promo,
         count(*) FILTER (WHERE on_promo) OVER (PARTITION BY segment, market, week_ending) AS n_promo
  FROM v_sales WHERE segment = ?
)
SELECT s.*, s.n_promo - CAST(s.on_promo AS INT) AS other_promos,
       r.temp_anomaly_c, r.temp_normal_c, r.holiday_groups
FROM s LEFT JOIN v_region_week r USING (region, week_ending)
"""


def _fourier(week_ending: pd.Series, k_max: int) -> pd.DataFrame:
    doy = pd.to_datetime(week_ending).dt.dayofyear.values - 3          # middle of the week
    return pd.DataFrame({f"{f}{k}": fn(2 * np.pi * k * doy / 365.25)
                         for k in range(1, k_max + 1) for f, fn in (("sin", np.sin), ("cos", np.cos))})


def _groups(v) -> list:
    return list(v) if isinstance(v, (list, tuple, np.ndarray)) else []


def _design(d: pd.DataFrame, groups: list[str], k: int, warm_c: float) -> pd.DataFrame:
    X = _fourier(d.week_ending, k)
    for g in groups:
        X[f"h_{g}"] = d.holiday_groups.map(lambda v, g=g: float(g in _groups(v))).values
    warm = (d.temp_normal_c.fillna(0) >= warm_c).astype(float).values
    X["warm_temp_anomaly"] = warm * d.temp_anomaly_c.fillna(0).values
    X["log_price"] = np.log(d.base_price.astype(float).values)
    X["log_acv"] = np.log(d.acv.astype(float).clip(lower=1).fillna(1).values)      # none sent: no effect fitted
    X["other_promos"] = d.other_promos.astype(float).values
    return X


def _within(df: pd.DataFrame, cols: list[str], series: pd.Series, t: np.ndarray) -> pd.DataFrame:
    """Remove a level and a linear trend per series from every column (Frisch-Waugh)."""
    out = df[cols].copy()
    for _, ix in series.groupby(series).indices.items():
        A = np.c_[np.ones(len(ix)), t[ix]]
        Y = out.iloc[ix].to_numpy()
        beta, *_ = np.linalg.lstsq(A, Y, rcond=None)
        out.iloc[ix] = Y - A @ beta
    return out


def fit(segment: str, k: int | None = None, warm_c: float | None = None, cutoff=None) -> dict:
    """`cutoff` (a week-ending date) fits on earlier weeks only, for out-of-sample tests."""
    k = k or config.SEASONAL["fourier_k"]
    warm_c = config.SEASONAL["warm_normal_c"] if warm_c is None else warm_c
    key = (segment, k, warm_c, str(cutoff), model_key())
    if key in _CACHE:
        return _CACHE[key]
    con = connect(read_only=True)
    try:
        d = con.execute(_SQL, [segment]).df()
    finally:
        con.close()
    d = d[(~d.on_promo) & (~d.post_promo.fillna(False).astype(bool)) & (d.units > 0)]
    if cutoff is not None:
        d = d[pd.to_datetime(d.week_ending) < pd.Timestamp(cutoff)]
    d = d.reset_index(drop=True)
    counts = {}
    for v, reg, wk in zip(d.holiday_groups, d.region, d.week_ending):
        for g in _groups(v):
            counts.setdefault(g, set()).add((reg, wk))
    groups = sorted(g for g, s in counts.items() if len(s) >= MIN_OCCURRENCES)
    X = _design(d, groups, k, warm_c)
    X["y"] = np.log(d.units.astype(float).values)
    series = d.upc + "|" + d.market
    t = (pd.to_datetime(d.week_ending) - pd.Timestamp("2025-01-01")).dt.days.values / 365.25
    cols = list(X.columns)
    W = _within(X, cols, series, t)
    y = W.pop("y")
    W = W.loc[:, W.std() > 1e-9]                    # e.g. no price change in this segment: drop log_price
    res = sm.OLS(y, W).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d.week_ending)[0]})
    holidays = {}
    for g in calendar.GROUP_LABEL:
        prior = calendar.prior_for(g)
        if g in groups:
            b, se = res.params[f"h_{g}"], res.bse[f"h_{g}"]
            holidays[g] = {"label": calendar.GROUP_LABEL[g], "multiplier": float(np.exp(b)),
                           "low": float(np.exp(b - 1.96 * se)), "high": float(np.exp(b + 1.96 * se)),
                           "weeks_seen": len(counts[g]), "source": "fitted on our sales",
                           "m5_prior": prior["multiplier"]}
        else:
            holidays[g] = {"label": calendar.GROUP_LABEL[g], "multiplier": prior["multiplier"],
                           "low": prior["low"], "high": prior["high"], "weeks_seen": len(counts.get(g, ())),
                           "source": "M5 prior (too few weeks in our data)", "m5_prior": prior["multiplier"]}
    wb, wse = res.params.get("warm_temp_anomaly", 0.0), res.bse.get("warm_temp_anomaly", 0.0)
    out = {
        "segment": segment, "k": k, "warm_c": warm_c, "n_weeks": int(res.nobs), "r2_within": float(res.rsquared),
        "fourier": {c: float(res.params[c]) for c in W.columns if c[:3] in ("sin", "cos")},
        "holidays": holidays,
        "weather_per_degree": {"effect": float(np.exp(wb) - 1), "low": float(np.exp(wb - 1.96 * wse) - 1),
                               "high": float(np.exp(wb + 1.96 * wse) - 1),
                               "note": f"per °C above normal, weeks with a normal of {warm_c:.0f} °C or more"},
        "price_elasticity": float(res.params.get("log_price", np.nan)),
        "acv_elasticity": float(res.params.get("log_acv", 0.0)),
        "other_promo_effect": float(np.exp(res.params.get("other_promos", 0.0)) - 1),
    }
    _CACHE[key] = out
    return out


def season_curve(model: dict, week_endings) -> np.ndarray:
    """Yearly season only, scaled to average 1 over a year."""
    F = _fourier(pd.Series(pd.to_datetime(week_endings)), model["k"])
    beta = np.array([model["fourier"].get(c, 0.0) for c in F.columns])
    year = _fourier(pd.Series(pd.date_range("2025-01-04", periods=52, freq="W-SAT")), model["k"])
    return np.exp(F.to_numpy() @ beta) / np.exp(year.to_numpy() @ beta).mean()


def index(segment: str, region: str, week_endings, weather_df: pd.DataFrame | None = None,
          model: dict | None = None) -> np.ndarray:
    """Season x holidays x weather multiplier for each week, for one segment in one region."""
    cacheable = weather_df is None and model is None
    m = model or fit(segment)
    we_key = tuple(pd.to_datetime(pd.Series(week_endings)).astype("int64"))
    key = (segment, region, we_key, m["k"], m["warm_c"], model_key())
    if cacheable and key in _INDEX:
        return _INDEX[key].copy()
    we = pd.to_datetime(pd.Series(week_endings)).reset_index(drop=True)
    idx = season_curve(m, we)
    G = calendar.week_groups(region, we)
    for g, h in m["holidays"].items():
        if g in G:
            idx = idx * np.where(G[g].values > 0, h["multiplier"], 1.0)
    if weather_df is None:
        weather_df = _weather()
    w = weather_df[weather_df.region == region].set_index("week_ending").reindex(we)
    warm = (w.temp_normal_c.fillna(0) >= m["warm_c"]).values
    per = np.log1p(m["weather_per_degree"]["effect"])
    idx = idx * np.where(warm, np.exp(per * w.temp_anomaly_c.fillna(0).values), 1.0)
    if cacheable:
        _INDEX[key] = idx
    return idx.copy()


def _weather() -> pd.DataFrame:
    if model_key() not in _WEATHER:
        con = connect(read_only=True)
        try:
            d = con.execute("SELECT region, week_ending, temp_anomaly_c, temp_normal_c FROM fact_weather").df()
        finally:
            con.close()
        _WEATHER.clear()
        _WEATHER[model_key()] = d
        return d
    return _WEATHER[model_key()]


def drivers_index(model: dict, base_price, acv) -> np.ndarray:
    """Regular price and distribution moves, as a multiplier around 1: a price rise or a lost
    listing lowers what the item would sell anyway. Missing values count as no change."""
    p = pd.Series(base_price, dtype=float).ffill().bfill()
    a = pd.Series(acv, dtype=float).clip(lower=1).ffill().bfill()
    e = model["price_elasticity"] if np.isfinite(model["price_elasticity"]) else 0.0
    out = np.exp(e * np.log(p / p.mean()) + model["acv_elasticity"] * np.log(a / a.mean()))
    return out.fillna(1.0).to_numpy()


def series_index(segment: str, region: str, series: pd.DataFrame, model: dict | None = None) -> np.ndarray:
    """Season x holidays x weather x regular price x distribution, per week of a promo_series
    frame: everything the promo baseline divides out before taking its median."""
    m = model or fit(segment)
    return index(segment, region, series.week_ending, model=model) * drivers_index(m, series.base_price, series.acv)
