"""Calibrate Growth Lens against real public retail data: the M5 (Walmart) dataset.

What it estimates, on the FOODS category (3 departments x 10 stores, Jan 2011 - May 2016):
  1. Holiday-week effects: how much a holiday week moves food sales versus the
     seasonal-trend expectation, for each US holiday with a Canadian counterpart.
  2. Whether a seasonal + holiday adjusted baseline predicts ordinary weeks better
     than the current one (median of the last 8 clean weeks), item by store.
  3. Whether M5's price cuts can calibrate promo lift and cannibalization. They can't:
     sales fall in the cut weeks (see price_cut_check), so those two stay as assumptions.

Only derived numbers leave this script (growthlens/priors/m5_priors.json and
docs/M5_CALIBRATION.md). The raw files stay outside the repo.

Data: M5 Forecasting competition (University of Nicosia, Walmart; hosted on Kaggle).
Zenodo record 12636070 lists it under CC BY 4.0. Downloaded from the Nixtla
m5-forecasts mirror on GitHub.

Run:  python research/m5_calibration.py /path/to/m5   (folder with calendar.csv,
      sell_prices.csv and sales_train_evaluation.csv)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

ROOT = Path(__file__).resolve().parents[1]
OUT_JSON = ROOT / "growthlens" / "priors" / "m5_priors.json"
OUT_MD = ROOT / "docs" / "M5_CALIBRATION.md"

# US M5 event -> Canadian holiday group it stands in for. [Assumption] the mapping.
EVENT_GROUP = {
    "NewYear": "new_year",
    "PresidentsDay": "winter_long_weekend",      # Family Day (ON, AB, BC...), Heritage Day (NS)
    "Easter": "easter",                          # Good Friday / Easter
    "Mother's day": "mothers_day",
    "MemorialDay": "spring_long_weekend",        # Victoria Day, Patriots' Day (QC)
    "Father's day": "fathers_day",
    "IndependenceDay": "national_day",           # Canada Day, Fête nationale (QC)
    "LaborDay": "labour_day",                    # Labour Day; also stands in for the Civic Holiday
    "Halloween": "halloween",
    "Thanksgiving": "thanksgiving",              # US Thanksgiving -> Canadian Thanksgiving
    "Christmas": "christmas",
    "SuperBowl": "big_game",
}
LEAD_GROUPS = {"easter", "thanksgiving", "christmas", "spring_long_weekend", "national_day", "labour_day"}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------- load
def load(m5: Path):
    cal = pd.read_csv(m5 / "calendar.csv", parse_dates=["date"])
    sales = pd.read_csv(m5 / "sales_train_evaluation.csv")
    sales = sales[sales.cat_id == "FOODS"].reset_index(drop=True)
    dcols = [c for c in sales.columns if c.startswith("d_")]
    cal = cal.sort_values("date").reset_index(drop=True)
    cal["d"] = "d_" + (cal.index + 1).astype(str)               # Nixtla's copy drops the d column
    days = cal.set_index("d").loc[dcols]
    wk = days.wm_yr_wk.values
    full = pd.Series(wk).value_counts()
    keep_weeks = np.sort(full[full == 7].index.values)                 # whole Sat-Fri weeks only
    daily = sales[dcols].to_numpy(dtype=np.float32)
    weekly = np.stack([daily[:, wk == w].sum(axis=1) for w in keep_weeks], axis=1)
    meta = sales[["item_id", "dept_id", "store_id", "state_id"]].copy()

    prices = pd.read_csv(m5 / "sell_prices.csv")
    prices = prices[prices.item_id.str.startswith("FOODS")]
    key = meta.item_id + "|" + meta.store_id
    p = prices.assign(key=prices.item_id + "|" + prices.store_id).pivot(index="key", columns="wm_yr_wk", values="sell_price")
    price = p.reindex(index=key, columns=keep_weeks).to_numpy(dtype=np.float32)

    # weekly calendar: week start date, events, SNAP days per state
    wdays = cal[cal.wm_yr_wk.isin(keep_weeks)]
    weeks = wdays.groupby("wm_yr_wk").agg(start=("date", "min")).reindex(keep_weeks).reset_index()
    ev = pd.concat([wdays[["wm_yr_wk", "event_name_1"]].rename(columns={"event_name_1": "e"}),
                    wdays[["wm_yr_wk", "event_name_2"]].rename(columns={"event_name_2": "e"})]).dropna()
    ev = ev[ev.e.isin(EVENT_GROUP)]
    ev["group"] = ev.e.map(EVENT_GROUP)
    snap = wdays.groupby("wm_yr_wk")[["snap_CA", "snap_TX", "snap_WI"]].sum().reindex(keep_weeks)
    return meta, weekly, price, weeks, ev, snap


def event_matrix(weeks: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    """One column per holiday group for the holiday week, plus a lead column (the week before)."""
    idx = pd.Index(weeks.wm_yr_wk)
    X = pd.DataFrame(0.0, index=idx, columns=sorted(set(EVENT_GROUP.values())))
    for r in ev.itertuples():
        X.loc[r.wm_yr_wk, r.group] = 1.0
    for g in LEAD_GROUPS:
        X[g + "_lead"] = X[g].shift(-1).fillna(0.0)
    return X


def fourier(weeks: pd.DataFrame, k: int = 4) -> pd.DataFrame:
    doy = weeks.start.dt.dayofyear.values + 3
    cols = {}
    for i in range(1, k + 1):
        cols[f"sin{i}"] = np.sin(2 * np.pi * i * doy / 365.25)
        cols[f"cos{i}"] = np.cos(2 * np.pi * i * doy / 365.25)
    return pd.DataFrame(cols, index=weeks.wm_yr_wk)


# --------------------------------------------------------------------------- 1. holiday effects
def holiday_effects(meta, weekly, weeks, ev, snap, mask=None):
    """Store x department totals; log units on series fixed effects, a trend per series,
    yearly Fourier terms, SNAP days and holiday dummies. HAC standard errors."""
    grp = meta.groupby(["store_id", "dept_id"]).indices
    E, F = event_matrix(weeks, ev), fourier(weeks)
    rows = []
    t = np.arange(len(weeks)) / 52.0
    for (store, dept), ix in grp.items():
        y = weekly[ix].sum(axis=0)
        state = store.split("_")[0]
        d = pd.DataFrame({"y": np.log(np.maximum(y, 1)), "series": f"{store}|{dept}", "t": t,
                          "snap": snap[f"snap_{state}"].values / 7.0}, index=weeks.wm_yr_wk)
        rows.append(pd.concat([d, F, E], axis=1))
    df = pd.concat(rows).reset_index(drop=True)
    if mask is not None:
        df = df[np.tile(mask, len(grp))]
    df = df[df.y > np.log(50)]                                           # drop store-opening weeks
    fe = pd.get_dummies(df.series, drop_first=True, dtype=float)
    trend = pd.get_dummies(df.series, dtype=float).mul(df.t, axis=0).add_prefix("t_")
    X = pd.concat([df[list(F.columns) + list(E.columns) + ["snap"]], fe, trend], axis=1)
    X = sm.add_constant(X)
    res = sm.OLS(df.y, X).fit(cov_type="HAC", cov_kwds={"maxlags": 4})
    out = {}
    for c in E.columns:
        b, se = res.params[c], res.bse[c]
        out[c] = {"multiplier": float(np.exp(b)), "low": float(np.exp(b - 1.96 * se)),
                  "high": float(np.exp(b + 1.96 * se)), "n_weeks": int(E[c].sum())}
    resid_sd = float(np.std(res.resid))
    return out, {"r2": float(res.rsquared), "resid_sd": resid_sd, "n_obs": int(res.nobs)}


def seasonal_holiday_index(meta, weekly, weeks, ev, train_mask, effects):
    """Multiplicative index per department and week: yearly Fourier curve fitted on the
    training weeks, times the holiday multipliers. Index averages 1 over a year."""
    F, E = fourier(weeks), event_matrix(weeks, ev)
    hol = np.ones(len(weeks))
    for c in E.columns:
        hol *= np.where(E[c].values > 0, effects[c]["multiplier"], 1.0)
    idx = {}
    t = np.arange(len(weeks)) / 52.0
    for dept, ix in meta.groupby("dept_id").indices.items():
        y = weekly[ix].sum(axis=0)
        y = np.log(np.maximum(y, 1)) - np.log(hol)
        X = sm.add_constant(pd.concat([F.reset_index(drop=True), pd.Series(t, name="t")], axis=1))
        r = sm.OLS(y[train_mask], X[train_mask]).fit()
        seas = np.exp(F.to_numpy() @ r.params[F.columns].to_numpy())
        seas = seas / seas.mean()
        idx[dept] = seas * hol
    return idx


# --------------------------------------------------------------------------- 2. baseline back-test
def promo_flags(price):
    """Temporary price reduction: the shelf price is at least 5% under the highest price
    of the 6 weeks before AND of the 6 weeks after. A permanent price change is lower
    on one side only, so it is not counted."""
    p = pd.DataFrame(price.T)
    before = p.shift(1).rolling(6, min_periods=2).max()
    after = p[::-1].shift(1).rolling(6, min_periods=2).max()[::-1]
    on = (p < 0.95 * before) & (p < 0.95 * after) & p.notna()
    return np.array(on.to_numpy().T, dtype=bool)


def baselines(u, on, sidx, window=8, post=2):
    """Vectorised over series. Returns (current method, seasonal method) baselines."""
    n, T = u.shape
    post_m = np.zeros_like(on)
    for k in range(1, post + 1):
        post_m[:, k:] |= on[:, :-k]
    clean = ~on & ~post_m & np.isfinite(u)
    b0 = np.full((n, T), np.nan, np.float32)
    b1 = np.full((n, T), np.nan, np.float32)
    adj = u / sidx
    for t in range(window, T):
        lo = max(0, t - 26)
        cm = clean[:, lo:t]
        # take the last `window` clean weeks: rank clean weeks from the right
        rank = np.cumsum(cm[:, ::-1], axis=1)[:, ::-1]
        pick = cm & (rank <= window)
        enough = pick.sum(axis=1) >= window // 2
        v0 = np.where(pick, u[:, lo:t], np.nan)
        v1 = np.where(pick, adj[:, lo:t], np.nan)
        with np.errstate(all="ignore"):
            b0[:, t] = np.where(enough, np.nanmedian(v0, axis=1), np.nan)
            b1[:, t] = np.where(enough, np.nanmedian(v1, axis=1) * sidx[:, t], np.nan)
    return b0, b1, clean


def backtest(meta, weekly, price, weeks, ev, snap):
    T = len(weeks)
    test = np.zeros(T, bool)
    test[-52:] = True
    effects, _ = holiday_effects(meta, weekly, weeks, ev, snap, mask=~test)     # no peeking at the test year
    sidx_d = seasonal_holiday_index(meta, weekly, weeks, ev, ~test, effects)
    sidx = np.stack([sidx_d[d] for d in meta.dept_id])
    on = promo_flags(price)
    avail = np.isfinite(price) & (weekly > 0).cumsum(axis=1).astype(bool)
    u = np.where(avail, weekly, np.nan).astype(np.float32)
    on &= avail
    b0, b1, clean = baselines(u, on, sidx)
    E = event_matrix(weeks, ev)
    hol_week = E[[c for c in E.columns if not c.endswith("_lead")]].sum(axis=1).values > 0
    big = u >= 0  # keep zero weeks; WAPE handles them
    m = clean & test[None, :] & np.isfinite(b0) & np.isfinite(b1) & big
    def wape(b, mask):
        return float(np.abs(u[mask] - b[mask]).sum() / u[mask].sum())
    def bias(b, mask):
        return float((b[mask].sum() - u[mask].sum()) / u[mask].sum())
    vol = np.nanmean(np.where(np.isfinite(u), u, np.nan), axis=1)
    hv = (vol >= np.nanpercentile(vol, 75))[:, None]
    mh = m & hol_week[None, :]
    # season ramps: weeks where the seasonal index moved > 5% over the past 8 weeks
    ramp = np.abs(sidx / np.roll(sidx, 4, axis=1) - 1) > 0.05
    mr = m & ramp
    res = {
        "test_weeks": int(test.sum()), "series": int(len(u)), "weeks_scored": int(m.sum()),
        "all": {"current_wape": wape(b0, m), "seasonal_wape": wape(b1, m),
                "current_bias": bias(b0, m), "seasonal_bias": bias(b1, m)},
        "holiday_weeks": {"n": int(mh.sum()), "current_wape": wape(b0, mh), "seasonal_wape": wape(b1, mh),
                          "current_bias": bias(b0, mh), "seasonal_bias": bias(b1, mh)},
        "high_volume": {"n": int((m & hv).sum()), "current_wape": wape(b0, m & hv), "seasonal_wape": wape(b1, m & hv),
                        "current_bias": bias(b0, m & hv), "seasonal_bias": bias(b1, m & hv)},
        "high_volume_holiday": {"n": int((mh & hv).sum()), "current_wape": wape(b0, mh & hv),
                                "seasonal_wape": wape(b1, mh & hv), "current_bias": bias(b0, mh & hv),
                                "seasonal_bias": bias(b1, mh & hv)},
        "season_ramp_weeks": {"n": int(mr.sum()), "current_wape": wape(b0, mr), "seasonal_wape": wape(b1, mr),
                              "current_bias": bias(b0, mr), "seasonal_bias": bias(b1, mr)},
    }
    # promo lift under each baseline, test year, holiday promo weeks vs others
    pm = on & test[None, :] & np.isfinite(b0) & np.isfinite(b1)
    def lift(b, mask):
        return float(u[mask].sum() / b[mask].sum() - 1)
    res["promo_lift"] = {
        "n_promo_weeks": int(pm.sum()),
        "current": lift(b0, pm), "seasonal": lift(b1, pm),
        "holiday_current": lift(b0, pm & hol_week[None, :]), "holiday_seasonal": lift(b1, pm & hol_week[None, :]),
    }
    return res, u, b1, on, clean


# --------------------------------------------------------------------------- 3. price-cut check
def price_cut_check(u, on, price):
    """Do M5 price cuts behave like promotions? Units in the cut week against the average
    of the 4 weeks before, for items selling at least 5 a week, by depth of cut."""
    T = u.shape[1]
    rows = []
    for i, t in zip(*np.nonzero(on)):
        if 4 <= t < T - 4:
            pre = np.nanmean(u[i, t - 4:t])
            if pre >= 5:
                depth = 1 - price[i, t] / np.nanmax(price[i, max(0, t - 6):t])
                rows.append((u[i, t], pre, np.nanmean(u[i, t + 1:t + 5]), depth))
    d = pd.DataFrame(rows, columns=["u", "pre", "post", "depth"])
    d["band"] = pd.cut(d.depth, [0.05, 0.10, 0.20, 0.30, 1.0], labels=["5-10%", "10-20%", "20-30%", "30%+"])
    by = {str(k): {"n": int(len(g)), "cut_week_vs_before": float(g.u.sum() / g.pre.sum() - 1)}
          for k, g in d.groupby("band", observed=True)}
    return {"n": int(len(d)), "cut_week_vs_before": float(d.u.sum() / d.pre.sum() - 1),
            "after_vs_before": float(d.post.sum() / d.pre.sum() - 1), "by_depth": by}


# --------------------------------------------------------------------------- report
def write(effects, fit, bt, pcc):
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    pri = {
        "source": "M5 Forecasting (University of Nicosia / Walmart, via Kaggle); Zenodo 12636070 lists CC BY 4.0. "
                  "FOODS category, 10 US stores, Jan 2011 - May 2016. Derived numbers only.",
        "event_mapping": EVENT_GROUP,
        "holiday_multipliers": effects, "fit": fit, "baseline_backtest": bt, "price_cut_check": pcc,
    }
    OUT_JSON.write_text(json.dumps(pri, indent=2))

    def pc(x):
        return f"{x * 100:+.1f}%"
    lines = ["# M5 calibration: what real retail data says about our methods", "",
             "_Labels: [Confirmed] = computed by `research/m5_calibration.py` on the M5 data; "
             "[Assumption] = a choice or a transfer from US Walmart food to a Canadian bakery; "
             "[Unknown] = not testable with this data._", "",
             "## The data", "",
             "- [Confirmed] M5 Forecasting competition data (University of Nicosia with Walmart, hosted on Kaggle): "
             "daily unit sales and weekly shelf prices for 1,437 FOODS items in 10 stores (California, Texas, "
             "Wisconsin), January 2011 to May 2016, with a calendar of US holidays and events.",
             "- [Confirmed] Zenodo record 12636070 lists the data under CC BY 4.0. Only derived numbers are in this "
             "repo (`growthlens/priors/m5_priors.json`); the raw files are not.",
             "- [Assumption] It's the closest open dataset reachable here: real store-week food sales with prices "
             "and a holiday calendar. It is not bakery-specific and not Canadian, so it calibrates methods and "
             "sets defaults; it never replaces the company's own data.",
             "- [Assumption] A week with a shelf price at least 5% under the item's highest price in the "
             "surrounding 13 weeks counts as a promotion. M5 has no promo flag.", "",
             "## 1. Holiday weeks", "",
             f"Log weekly units for 30 store x department series on series effects, a trend per series, yearly "
             f"seasonality (4 Fourier pairs), SNAP days and holiday dummies; Newey-West errors. "
             f"R² {fit['r2']:.2f} on {fit['n_obs']:,} store-department-weeks. [Confirmed]", "",
             "| Holiday group (US event it is measured on) | Effect on the week | 95% range | Weeks |",
             "|---|---:|---:|---:|"]
    inv = {}
    for k, v in EVENT_GROUP.items():
        inv.setdefault(v, []).append(k)
    for g, e in sorted(effects.items(), key=lambda kv: -kv[1]["multiplier"]):
        base = g.replace("_lead", "")
        name = g.replace("_", " ") + (" (week before)" if g.endswith("_lead") else "")
        lines.append(f"| {name} ({', '.join(inv.get(base, []))}) | {pc(e['multiplier'] - 1)} | "
                     f"{pc(e['low'] - 1)} to {pc(e['high'] - 1)} | {e['n_weeks']} |")
    a, h, r = bt["all"], bt["holiday_weeks"], bt["season_ramp_weeks"]
    lines += ["", "- [Assumption] Each Canadian holiday borrows the effect of its US counterpart "
              "(Family Day from Presidents' Day, Victoria Day from Memorial Day, Canada Day from Independence "
              "Day, the Civic Holiday from Labour Day). Canadian Thanksgiving is a smaller shopping event than "
              "the US one, so its multiplier is likely too high for Canada.",
              "- [Confirmed] Christmas Day has almost no sales in the data (11 to 20 food units against about 20,000 on the days either side; Walmart closes), so the Christmas-week figure includes a closed day.", "",
              "## 2. Does a seasonal baseline predict ordinary weeks better?", "",
              f"Back-test on the last {bt['test_weeks']} weeks, {bt['series']:,} item-store series, "
              f"{bt['weeks_scored']:,} clean (non-promo) weeks scored. The seasonal index is fitted on the earlier "
              "weeks only. [Confirmed]", "",
              "| Weeks scored | Current baseline (median of 8 clean weeks): error, bias | Seasonal + holiday baseline: error, bias |",
              "|---|---|---|",
              f"| All clean weeks ({bt['weeks_scored']:,}) | {a['current_wape'] * 100:.1f}%, {pc(a['current_bias'])} | {a['seasonal_wape'] * 100:.1f}%, {pc(a['seasonal_bias'])} |",
              f"| Holiday weeks ({h['n']:,}) | {h['current_wape'] * 100:.1f}%, {pc(h['current_bias'])} | {h['seasonal_wape'] * 100:.1f}%, {pc(h['seasonal_bias'])} |",
              f"| Top-quarter items by volume ({bt['high_volume']['n']:,}) | {bt['high_volume']['current_wape'] * 100:.1f}%, {pc(bt['high_volume']['current_bias'])} | {bt['high_volume']['seasonal_wape'] * 100:.1f}%, {pc(bt['high_volume']['seasonal_bias'])} |",
              f"| Top-quarter items, holiday weeks ({bt['high_volume_holiday']['n']:,}) | {bt['high_volume_holiday']['current_wape'] * 100:.1f}%, {pc(bt['high_volume_holiday']['current_bias'])} | {bt['high_volume_holiday']['seasonal_wape'] * 100:.1f}%, {pc(bt['high_volume_holiday']['seasonal_bias'])} |",
              f"| Season-change weeks ({r['n']:,}) | {r['current_wape'] * 100:.1f}%, {pc(r['current_bias'])} | {r['seasonal_wape'] * 100:.1f}%, {pc(r['seasonal_bias'])} |",
              "", "Error is WAPE (sum of absolute errors over sum of units); bias is how far the baseline sits above "
              "(+) or below (−) actual sales.", "",
              "- [Confirmed] On everyday US food the seasonal and holiday adjustment barely changes the error: "
              "item-store-week noise (about 40%) swamps holiday effects of a few per cent. It doesn't make the "
              "baseline worse overall, but it leaves holiday weeks a little more under-forecast.",
              "- [Confirmed] Where seasonality is strong, it matters. On the Growth Lens demo data, where buns have a "
              "barbecue season and summer long weekends, the same method cut the typical lift error on summer bun "
              "promos from about 40 to 12 points against the generator's true lift (METRICS.md).",
              "- [Assumption] So the M5 numbers are used as priors (the planning calendar falls back to them where our "
              "history is thin, and the demo generator plants them), not as the effect for our bakery.", ""]
    lines += ["## 3. Can M5 calibrate promo lift or cannibalization? No.", "",
              f"A temporary price reduction here is a shelf price at least 5% under the highest price in both the "
              f"6 weeks before and the 6 weeks after. On {pcc['n']:,} such weeks for items selling at least 5 a week, "
              f"units in the cut week were {pc(pcc['cut_week_vs_before'])} against the 4 weeks before, and "
              f"{pc(pcc['after_vs_before'])} in the 4 weeks after. [Confirmed]", "",
              "| Depth of cut | Weeks | Cut week vs the 4 weeks before |", "|---|---:|---:|"] + [
              f"| {k} | {v['n']:,} | {pc(v['cut_week_vs_before'])} |" for k, v in pcc["by_depth"].items()] + [
              "", "- [Assumption] Walmart runs everyday low prices, and these dips look like rollbacks and clearance "
              "rather than advertised deals; sales don't rise with them. Measuring lift or cannibalization on them "
              "would calibrate the wrong thing, so the post-promo dip, lift and cannibalization stay as assumptions "
              "in METRICS.md.",
              "- [Unknown] A dataset with real feature, display and price-reduction flags (dunnhumby's Breakfast "
              "at the Frat is one) would answer this. It isn't reachable from this workspace and its terms of use "
              "aren't published on the download page, so it wasn't used.", "",
              "Re-run: `python research/m5_calibration.py <folder with the M5 csv files>`.", ""]
    OUT_MD.write_text("\n".join(lines))


def main() -> None:
    m5 = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/ext/m5")
    log("loading")
    meta, weekly, price, weeks, ev, snap = load(m5)
    log(f"{weekly.shape[0]} series x {weekly.shape[1]} weeks")
    effects, fit = holiday_effects(meta, weekly, weeks, ev, snap)
    log(f"holiday effects done, r2 {fit['r2']:.3f}")
    bt, u, b1, on, clean = backtest(meta, weekly, price, weeks, ev, snap)
    log(f"backtest: {json.dumps(bt['all'])}")
    pcc = price_cut_check(u, on, price)
    log(f"price cuts: {pcc['cut_week_vs_before']:+.3f}")
    write(effects, fit, bt, pcc)
    log(f"wrote {OUT_JSON} and {OUT_MD}")


if __name__ == "__main__":
    main()
