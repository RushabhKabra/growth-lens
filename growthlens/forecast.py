"""13-week sales forecast: /api/forecast and `python -m growthlens.forecast`.

One regression per series (our brands or the whole category; in total or by retailer,
region or segment), fitted on the log of weekly dollars:

    log(dollars) = level + trend                 (per year)
                 + yearly season                 (2 Fourier pairs on the day of the year)
                 + holiday weeks                 (calendar groups, weighted by each region's share
                                                  of the series' sales; groups seen at least twice)
                 + share of dollars on promotion

Future weeks take holidays from the calendar and the promotion share of the same week a year
earlier. [Assumption] promotions repeat last year's pattern; there is no committed promo plan.
Weather is left out: next quarter's weather is not known.

The backtest refits from 13 past starting points (13 to 37 weeks before the latest week, every
other week), forecasts the next 13 weeks each time, and compares with "same week last year". A
forecast that does not beat that simple rule should not be trusted, and the page says so.

Ranges come from those backtest errors, not from the regression's own interval: the regression's
80% interval caught only 25-50% of real weeks, because promotions move between weeks from one
year to the next. A week's range is the forecast up or down by the 80th percentile of the
backtest's absolute log error. The 13-week total uses the 90th percentile of the backtest's
13-week totals: there are only 13 of them and they overlap, and at the 80th percentile they
caught 74% of real totals, at the 90th 84%. The coverage shown is leave-one-out: each starting
point is scored with ranges set from the other starting points only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from . import attributes, calendar
from .db import connect

HORIZON = 13
K = 2
LEVEL = 0.80
ORIGINS = tuple(range(13, 38, 2))
TOTAL_LEVEL = 0.90
SCOPES = {"ours": "is_ours", "all": "TRUE"}
BYS = ("total", "banner", "region", "segment")

_SQL = """
SELECT {key} AS key, region, week_ending, sum(dollars) AS dollars,
       coalesce(sum(dollars) FILTER (WHERE on_promo), 0) AS promo_dollars
FROM v_sales WHERE {cond} AND ($attr_upcs = [''] OR list_contains($attr_upcs, upc))
GROUP BY ALL ORDER BY key, week_ending
"""


def history(scope: str = "ours", by: str = "total", attr: str = "All") -> pd.DataFrame:
    if scope not in SCOPES:
        raise ValueError("scope must be ours or all")
    if by not in BYS:
        raise ValueError("by must be total, banner, region or segment")
    key = "'Total'" if by == "total" else by
    with connect(read_only=True) as con:
        df = con.execute(_SQL.format(key=key, cond=SCOPES[scope]), {"attr_upcs": attributes.sql_filter(attr)}).df()
    if df.empty:
        raise ValueError(f"No sales for products tagged '{attr}'" + (" among our brands" if scope == "ours" else ""))
    df["week_ending"] = pd.to_datetime(df.week_ending)
    return df


def _fourier(we: pd.Series) -> pd.DataFrame:
    doy = pd.to_datetime(we).dt.day_of_year.to_numpy() - 3
    return pd.DataFrame({f"{f}{k}": fn(2 * np.pi * k * doy / 365.25)
                         for k in range(1, K + 1) for f, fn in (("sin", np.sin), ("cos", np.cos))})


def _holidays(we: pd.Series, weights: dict[str, float]) -> pd.DataFrame:
    """Each holiday group's exposure per week: the share of the series' sales in regions
    where that week is the group's shopping week."""
    we = pd.Series(pd.to_datetime(we)).reset_index(drop=True)
    out = pd.DataFrame(0.0, index=range(len(we)), columns=sorted(calendar.GROUP_LABEL))
    for region, w in weights.items():
        out += w * calendar.week_groups(region, we).astype(float).to_numpy()
    return out


def _design(we, t0, H, promo, groups) -> pd.DataFrame:
    """H: holiday exposure indexed by week_ending, covering every week asked for."""
    we = pd.Series(pd.to_datetime(we)).reset_index(drop=True)
    X = pd.DataFrame({"const": 1.0, "trend": (we - t0).dt.days.to_numpy() / 365.25})
    X = pd.concat([X, _fourier(we), H.loc[we, groups].reset_index(drop=True).add_prefix("h_")], axis=1)
    X["promo_share"] = np.asarray(promo, dtype=float)
    return X


def _fit_predict(s: pd.DataFrame, H: pd.DataFrame, horizon: int) -> tuple[pd.DataFrame, dict]:
    """Fit on series `s` (week_ending, dollars, promo_share) and forecast `horizon` weeks.
    `forecast` is the middle; `low`/`high` are the regression's own interval (replaced later)."""
    s = s.reset_index(drop=True)
    t0 = s.week_ending.iloc[0]
    Hs = H.loc[s.week_ending]
    groups = [g for g in H.columns if (Hs[g] > 0.5).sum() >= 2]
    X = _design(s.week_ending, t0, H, s.promo_share, groups)
    model = sm.OLS(np.log(s.dollars.clip(lower=1)).to_numpy(), X).fit()

    future = pd.Series(pd.date_range(s.week_ending.iloc[-1] + pd.Timedelta(days=7), periods=horizon, freq="7D"))
    last_year = s.set_index("week_ending").promo_share
    promo = [last_year.get(w - pd.Timedelta(days=364), np.nan) for w in future]
    promo = pd.Series(promo).fillna(s.promo_share.mean()).to_numpy()
    Xf = _design(future, t0, H, promo, groups)
    p = model.get_prediction(Xf).summary_frame(alpha=1 - LEVEL)
    f = pd.DataFrame({"week_ending": future, "forecast": np.exp(p["mean"]).to_numpy(),
                      "low": np.exp(p["obs_ci_lower"]).to_numpy(), "high": np.exp(p["obs_ci_upper"]).to_numpy(),
                      "promo_share": promo})
    hol = H.loc[future, groups].reset_index(drop=True)
    f["holidays"] = [[calendar.GROUP_LABEL[g] for g in groups if row[g] > 0.5] for _, row in hol.iterrows()]
    info = {"trend_per_year": float(np.exp(model.params["trend"]) - 1),
            "promo_effect": float(np.exp(model.params["promo_share"] * 0.1) - 1),   # +10 pts of sales on promo
            "fit_r2": float(model.rsquared), "residual_sd": float(np.sqrt(model.scale)), "n_weeks": len(s)}
    return f, info


def _series(h: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Weekly series and its holiday exposure, through the end of the forecast horizon."""
    s = h.groupby("week_ending", as_index=False)[["dollars", "promo_dollars"]].sum()
    s["promo_share"] = (s.promo_dollars / s.dollars.where(s.dollars > 0)).fillna(0.0)
    by_region = h.groupby("region").dollars.sum()
    weights = (by_region / by_region.sum()).to_dict()
    weeks = pd.Series(pd.date_range(s.week_ending.iloc[0], periods=len(s) + HORIZON, freq="7D"))
    H = _holidays(weeks, weights)
    H.index = weeks
    return s[["week_ending", "dollars", "promo_share"]], H


def _q(x, level=LEVEL):
    """Symmetric band in log terms: the `level` quantile of the absolute log error."""
    q = float(np.quantile(np.abs(x), level))
    return -q, q


def backtest(s: pd.DataFrame, H: pd.DataFrame, origins=ORIGINS) -> dict:
    """Forecast 13 weeks from many past starting points and score against what happened.
    Returns the scores and the error percentiles that set the ranges."""
    actual = s.set_index("week_ending").dollars
    runs = []
    for back in origins:
        train = s.iloc[: len(s) - back]
        if len(train) < 60:
            continue
        f, _ = _fit_predict(train, H, HORIZON)
        a = actual.reindex(f.week_ending).to_numpy()
        ly = actual.reindex(f.week_ending - pd.Timedelta(days=364)).to_numpy()
        ok = ~np.isnan(a) & ~np.isnan(ly)
        if ok.sum() < HORIZON:
            continue
        runs.append({"f": f.forecast.to_numpy(), "a": a, "ly": ly})
    return score(runs)


def score(runs: list[dict]) -> dict:
    """How far off past forecasts (f) and "same week last year" (ly) were from what happened (a)."""
    if len(runs) < 3:
        return {}
    f = np.concatenate([r["f"] for r in runs]); a = np.concatenate([r["a"] for r in runs])
    ly = np.concatenate([r["ly"] for r in runs])
    week_ratio = [np.log(r["a"] / r["f"]) for r in runs]
    tot_ratio = np.array([np.log(r["a"].sum() / r["f"].sum()) for r in runs])
    inside, tot_inside = [], []
    for i, r in enumerate(runs):                                  # leave one starting point out
        lo, hi = _q(np.concatenate([w for j, w in enumerate(week_ratio) if j != i]))
        inside += list((week_ratio[i] >= lo) & (week_ratio[i] <= hi))
        tlo, thi = _q(np.delete(tot_ratio, i), TOTAL_LEVEL)
        tot_inside.append(tlo <= tot_ratio[i] <= thi)
    err, naive = float(np.mean(np.abs(f - a) / a)), float(np.mean(np.abs(ly - a) / a))
    return {"origins": len(runs), "weeks_scored": int(len(a)),
            "weekly_error": err, "naive_weekly_error": naive, "beats_naive": err < naive,
            "total_error": float(np.mean([abs(r["f"].sum() / r["a"].sum() - 1) for r in runs])),
            "naive_total_error": float(np.mean([abs(r["ly"].sum() / r["a"].sum() - 1) for r in runs])),
            "range_coverage": float(np.mean(inside)), "total_range_coverage": float(np.mean(tot_inside)),
            "level": LEVEL, "week_band": _q(np.concatenate(week_ratio)), "total_band": _q(tot_ratio, TOTAL_LEVEL)}


def forecast(scope: str = "ours", by: str = "total", history_weeks: int = 52, attr: str = "All") -> dict:
    h = history(scope, by, attr)
    out = []
    for key, g in h.groupby("key", sort=False):
        s, H = _series(g)
        f, info = _fit_predict(s, H, HORIZON)
        bt = backtest(s, H)
        if bt:                                       # ranges from out-of-sample errors
            lo, hi = bt.pop("week_band")
            f["low"], f["high"] = f.forecast * np.exp(lo), f.forecast * np.exp(hi)
            tlo, thi = bt.pop("total_band")
        else:
            tlo = thi = None
        actual = s.set_index("week_ending").dollars
        ly = actual.reindex(f.week_ending - pd.Timedelta(days=364)).to_numpy()
        last13 = float(s.dollars.iloc[-HORIZON:].sum())
        nxt = float(f.forecast.sum())
        hist = s.iloc[-history_weeks:]
        out.append({
            "key": key,
            "history": [{"week_ending": w.date().isoformat(), "dollars": float(d)} for w, d in zip(hist.week_ending, hist.dollars)],
            "forecast": [{"week_ending": r.week_ending.date().isoformat(), "forecast": float(r.forecast), "low": float(r.low),
                          "high": float(r.high), "year_ago": None if np.isnan(y) else float(y),
                          "promo_share": float(r.promo_share), "holidays": r.holidays}
                         for r, y in zip(f.itertuples(), ly)],
            "total": {"forecast": nxt,
                      "low": nxt * float(np.exp(tlo)) if tlo is not None else float(f.low.sum()),
                      "high": nxt * float(np.exp(thi)) if thi is not None else float(f.high.sum()),
                      "year_ago": float(np.nansum(ly)) if not np.isnan(ly).all() else None,
                      "vs_year_ago": float(nxt / np.nansum(ly) - 1) if not np.isnan(ly).all() else None,
                      "last_13": last13, "vs_last_13": nxt / last13 - 1},
            "drivers": info,
            "backtest": bt,
        })
    out.sort(key=lambda r: -r["total"]["forecast"])
    last = h.week_ending.max()
    return {"scope": scope, "by": by, "attr": attr, "horizon": HORIZON, "level": LEVEL,
            "last_actual_week": last.date().isoformat(),
            "first_week": (last + pd.Timedelta(days=7)).date().isoformat(),
            "last_week": (last + pd.Timedelta(days=7 * HORIZON)).date().isoformat(),
            "series": out,
            "method": ("Regression on log weekly dollars: trend, yearly season, holiday weeks from the calendar and "
                       "share of sales on promotion. Future promotions repeat the same weeks last year; weather is not "
                       f"forecast. Ranges are set from the backtest's own errors so that about {int(LEVEL * 100)}% "
                       "of real weeks fall inside.")}


if __name__ == "__main__":
    r = forecast()
    s = r["series"][0]
    print(f"{r['first_week']} to {r['last_week']}: {s['total']['forecast']:,.0f} "
          f"({s['total']['low']:,.0f} to {s['total']['high']:,.0f}), {s['total']['vs_year_ago']:+.1%} vs a year ago")
    print("backtest:", s["backtest"])
