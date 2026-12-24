"""Choose the model settings from the data: `make tune` (python -m growthlens.tune).

1. Post-promo weeks: for each of the 4 weeks after a promo, are sales measurably under the
   baseline (one-sided t-test, 5%)? The setting is the run of significant weeks from week 1.
2. Baseline window, trend on/off, yearly-season detail (Fourier pairs) and the warm-weather
   threshold: every combination is scored on how well its baseline predicts ordinary
   (clean) weeks in the last 26 weeks, with the seasonal model refitted on earlier weeks
   only and the trend fitted on earlier weeks only. Lowest error wins; a tie (within 0.1
   point) goes to the simpler setting.

Needs no "truth", so it runs the same on real data. On the demo data it also reports
whether the chosen settings measure promo lift closer to the generator's truth.
Writes config/tuned.json, which growthlens/config.py reads.
"""
from __future__ import annotations

import itertools
import json
from datetime import datetime

import numpy as np
import pandas as pd
from scipy import stats

from . import config, metrics, seasonal
from .db import connect, promo_series

HOLDOUT_WEEKS = 26
GRID = {"baseline_window_weeks": [4, 6, 8, 10, 13], "baseline_trend": [False, True],
        "fourier_k": [2, 3, 4], "warm_normal_c": [10.0, 12.0, 14.0]}


def _our_series() -> list[dict]:
    con = connect(read_only=True)
    try:
        combos = con.execute("SELECT DISTINCT brand, segment, market FROM v_sales WHERE is_ours").fetchall()
        out = []
        for brand, seg, market in combos:
            s = promo_series(brand, seg, market, con)
            out.append({"brand": brand, "segment": seg, "market": market, "region": market.split(" - ")[-1],
                        "weeks": pd.to_datetime(s.week_ending), "units": s.units.astype(float).to_numpy(),
                        "on": s.on_promo.to_numpy(bool),
                        "exclude": (s.competitor_promo.astype(bool) | s.sibling_promo.astype(bool)).to_numpy(),
                        "frame": s})
        return out
    finally:
        con.close()


def post_promo_weeks(series: list[dict], max_lag: int = 4) -> dict:
    """How many weeks after a promo are sales significantly under baseline?"""
    devs = {k: [] for k in range(1, max_lag + 1)}
    for s in series:
        ix = seasonal.series_index(s["segment"], s["region"], s["frame"])
        b = metrics.baseline(s["units"], s["on"], 8, max_lag, s["exclude"], index=ix)
        ends = np.flatnonzero(s["on"][:-1] & ~s["on"][1:])
        for e in ends:
            for k in range(1, max_lag + 1):
                j = e + k
                if j >= len(b) or s["on"][j] or s["exclude"][j] or not np.isfinite(s["units"][j]):
                    break
                devs[k].append(s["units"][j] / b[j] - 1)
    tests = {}
    chosen = 0
    for k in range(1, max_lag + 1):
        x = np.array(devs[k])
        t = stats.ttest_1samp(x, 0.0, alternative="less") if len(x) > 5 else None
        p = float(t.pvalue) if t is not None else 1.0
        tests[k] = {"n": int(len(x)), "mean_shortfall": float(x.mean()) if len(x) else None, "p_value": p}
        if p < 0.05 and chosen == k - 1:
            chosen = k
    return {"chosen": max(chosen, 1), "tests": tests}


_IX: dict = {}


def _index(s: dict, k: int, warm: float, cutoff) -> np.ndarray:
    key = (s["brand"], s["segment"], s["market"], k, warm, cutoff)
    if key not in _IX:
        m = seasonal.fit(s["segment"], k=k, warm_c=warm, cutoff=cutoff)
        _IX[key] = seasonal.series_index(s["segment"], s["region"], s["frame"], model=m)
    return _IX[key]


def _score(series: list[dict], window: int, trend: bool, k: int, warm: float, post: int, cutoff,
           by_week: dict | None = None) -> dict:
    """Out-of-sample error of the baseline on ordinary held-out weeks. With by_week, also adds each
    week's (baseline - actual, actual) sums across every series into it."""
    err = tot = bias = 0.0
    n = 0
    for s in series:
        ix = _index(s, k, warm, cutoff)
        test = (s["weeks"] >= cutoff).to_numpy()
        if trend:
            u_pre = np.where(test, np.nan, s["units"])                     # trend from earlier weeks only
            ix = ix * metrics.trend_index(u_pre, s["on"], post, s["exclude"], ix)
        b = metrics.baseline(s["units"] / ix, s["on"], window, post, s["exclude"]) * ix
        score = test & ~s["on"] & ~metrics.post_promo_mask(s["on"], post) & ~s["exclude"] \
            & np.isfinite(s["units"]) & np.isfinite(b)
        err += float(np.abs(s["units"][score] - b[score]).sum())
        bias += float((b[score] - s["units"][score]).sum())
        tot += float(s["units"][score].sum())
        n += int(score.sum())
        if by_week is not None:
            for w, d, u in zip(s["weeks"][score], (b - s["units"])[score], s["units"][score]):
                acc = by_week.setdefault(pd.Timestamp(w), [0.0, 0.0])
                acc[0] += float(d)
                acc[1] += float(u)
    return {"wape": err / tot, "bias": bias / tot, "weeks_scored": n}


def baseline_bias(series: list[dict], chosen: dict, cutoff) -> dict:
    """The part of the baseline's error that every series shares: for each held-out week, the
    baseline's error summed over all series as a share of actual units. Its mean is the shared bias
    and its spread across weeks gives a standard error (weeks, not series, are the independent units,
    so a shock common to one week counts once). Used for the systematic part of the ROI ranges."""
    wk: dict = {}
    _score(series, chosen["baseline_window_weeks"], chosen["baseline_trend"], chosen["fourier_k"],
           chosen["warm_normal_c"], chosen["post_promo_weeks"], cutoff, by_week=wk)
    r = np.array([d / u for d, u in wk.values() if u > 0])
    mean, se = float(r.mean()), float(r.std(ddof=1) / np.sqrt(len(r)))
    return {"mean": mean, "se": se, "weeks": int(len(r)), "band": abs(mean) + 1.96 * se}


def _truth_check(settings: dict) -> dict | None:
    """Demo data only: median absolute error of measured lift against the generator's truth."""
    if not (config.RAW_DIR / "_generator_truth.json").exists():
        return None
    from . import analytics
    saved = {k: config.ASSUMPTIONS[k] for k in ("baseline_window_weeks", "post_promo_weeks", "baseline_trend")}
    saved_s = dict(config.SEASONAL)
    try:
        config.ASSUMPTIONS.update({k: settings[k] for k in saved})
        config.SEASONAL.update({k: settings[k] for k in saved_s})
        analytics._PORTFOLIO_CACHE.clear()
        ev = analytics._portfolio_events(104)
        ev = ev[(ev.weeks == 1) & (ev.competitor_promo_weeks == 0) & (ev.sibling_promo_weeks == 0)]
        err = ev.lift_pct - ((1 - ev.depth_pct) ** -2.6 * 1.12 - 1)
        return {"events": int(len(ev)), "lift_error_median_abs": float(err.abs().median()),
                "lift_bias_median": float(err.median())}
    finally:
        config.ASSUMPTIONS.update(saved)
        config.SEASONAL.update(saved_s)
        analytics._PORTFOLIO_CACHE.clear()


def run(write: bool = True) -> dict:
    series = _our_series()
    weeks = series[0]["weeks"]
    cutoff = weeks.iloc[-HOLDOUT_WEEKS]
    post = post_promo_weeks(series)
    rows = []
    for window, trend, k, warm in itertools.product(*GRID.values()):
        r = _score(series, window, trend, k, warm, post["chosen"], cutoff)
        rows.append({"baseline_window_weeks": window, "baseline_trend": trend, "fourier_k": k,
                     "warm_normal_c": warm, **r})
    cand = pd.DataFrame(rows)
    # simplest first among near-ties: fewer Fourier pairs, no trend, the usual 8-week window, 12 °C
    cand["rank_key"] = list(zip(cand.wape.round(3), cand.fourier_k, cand.baseline_trend,
                                (cand.baseline_window_weeks - 8).abs(), (cand.warm_normal_c - 12).abs()))
    best = cand.sort_values("rank_key").iloc[0]
    chosen = {"baseline_window_weeks": int(best.baseline_window_weeks), "baseline_trend": bool(best.baseline_trend),
              "fourier_k": int(best.fourier_k), "warm_normal_c": float(best.warm_normal_c),
              "post_promo_weeks": int(post["chosen"])}
    default = {"baseline_window_weeks": 8, "baseline_trend": False, "fourier_k": 3, "warm_normal_c": 12.0,
               "post_promo_weeks": 2}
    d = cand[(cand.baseline_window_weeks == 8) & ~cand.baseline_trend & (cand.fourier_k == 3) & (cand.warm_normal_c == 12)]
    out = {"run_at": datetime.now().isoformat(timespec="seconds"),
           "holdout": {"weeks": HOLDOUT_WEEKS, "from": cutoff.date().isoformat(),
                       "weeks_scored": int(best.weeks_scored)},
           "chosen": chosen, "chosen_score": {"wape": float(best.wape), "bias": float(best.bias)},
           "default_score": {"wape": float(d.wape.iloc[0]), "bias": float(d.bias.iloc[0])},
           "post_promo_test": post,
           "baseline_bias": baseline_bias(series, chosen, cutoff),
           "candidates": cand.drop(columns="rank_key").sort_values("wape").to_dict("records"),
           "demo_truth_check": {"default": _truth_check(default), "chosen": _truth_check(chosen)}}
    if write:
        # results fitted on anything but the demo data stay in the data folder, not in published config/
        demo = (config.RAW_DIR / "_generator_truth.json").exists()
        path = config.TUNED_PATH if demo else config.DATA_DIR / "tuned.json"
        path.write_text(json.dumps(out, indent=2, default=float))
    return out


if __name__ == "__main__":
    r = run()
    print(json.dumps({k: r[k] for k in ("holdout", "chosen", "chosen_score", "default_score", "baseline_bias",
                                        "demo_truth_check")},
                     indent=2, default=float))
    print("post-promo test:", json.dumps(r["post_promo_test"]["tests"], default=float))
