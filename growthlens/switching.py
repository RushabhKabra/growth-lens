"""Where does a promotion's extra volume come from?

For every promo event of our items, against each item's seasonal baseline:
  own loss         units our OTHER items in the same group (buns, loaves, breakfast) and
                   market sold under their baseline during the event
  competitor loss  the same for other brands in the promoted segment

Weeks where the item that might lose was itself on promo, or was hit by another brand's
promo, are skipped, so one event's switching isn't mixed up with another's.

Pooled rates (with 95% ranges, errors clustered by market) are what the app applies to
each event, because a single event's losses are mostly noise:
  own rate         share of our extra units that came out of our own other items
  competitor rate  share of our extra units that came out of competitors (the retailer's
                   category doesn't gain these)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from . import company, config, metrics, seasonal
from .db import connect, load_all_promo_series, model_key, one_at_a_time, promo_series

_CACHE: dict = {}
EVENT_COLUMNS = ["brand", "segment", "market", "start", "weeks", "group", "incremental", "inc_own", "own_loss",
                 "inc_comp", "comp_loss", "comp_baseline", "comp_value", "own_value"]


def _series() -> pd.DataFrame:
    """Weekly units, seasonal baseline and promo flags for every brand x segment x market."""
    con = connect(read_only=True)
    try:
        combos = con.execute("SELECT brand, segment, market, bool_or(is_ours) FROM v_sales GROUP BY 1, 2, 3 ORDER BY 1, 2, 3").fetchall()
        load_all_promo_series(con)
        frames = []
        for brand, seg, market, ours in combos:
            s = promo_series(brand, seg, market, con)
            ix = seasonal.series_index(seg, market.split(" - ")[-1], s)
            s["units"] = s.units.astype(float)
            s["baseline"] = metrics.baseline(s.units, s.on_promo, config.ASSUMPTIONS["baseline_window_weeks"],
                                             config.ASSUMPTIONS["post_promo_weeks"],
                                             s.competitor_promo.astype(bool) | s.sibling_promo.astype(bool),
                                             index=ix, trend=config.ASSUMPTIONS["baseline_trend"])
            s["post"] = metrics.post_promo_mask(s.on_promo.to_numpy(bool), config.ASSUMPTIONS["post_promo_weeks"])
            frames.append(s.assign(brand=brand, segment=seg, market=market, ours=ours))
    finally:
        con.close()
    return pd.concat(frames, ignore_index=True)


def _rate(df: pd.DataFrame, y: str, x: str) -> dict:
    d = df[df[x] > 0].rename(columns={x: "inc_x"})
    if len(d) < 5 or d.market.nunique() < 2:
        return {"rate": 0.0, "low": 0.0, "high": 0.0, "events": int(len(d))}
    r = sm.OLS(d[y], d[["inc_x"]]).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d.market)[0]})
    b, se = float(r.params.iloc[0]), float(r.bse.iloc[0])
    return {"rate": b, "low": b - 1.96 * se, "high": b + 1.96 * se, "events": int(len(d))}


@one_at_a_time
def measure() -> dict:
    key = model_key()
    if key in _CACHE:
        return _CACHE[key]
    s = _series()
    s["dev"] = s.baseline - s.units                                     # shortfall vs baseline
    group = company.sibling_groups()
    # two of our brands in one segment also take sales from each other, named group or not
    pairs = s[s.ours].groupby("segment").brand.nunique()
    group = {**{seg: seg for seg, n in pairs.items() if n > 1}, **group}
    s["group"] = s.segment.map(group).astype(object).where(lambda x: x.notna(), None)
    ok = s.units.notna() & s.baseline.notna() & ~s.post            # an item in its own post-promo dip isn't measurable
    s["ok"] = ok
    s["value"] = s.dev * s.base_price
    # a week where a brand other than ours promoted in a segment: every item there is hit by it
    third = s[~s.ours & s.on_promo].groupby(["market", "segment", "week_ending"]).size().rename("third")
    s = s.join(third, on=["market", "segment", "week_ending"])
    s["third"] = s.third.notna()
    # What the other items lost, per week. Our siblings: every one measurable, none on promo or hit by a third brand.
    # Where only one of our items was on promo, the rest of its group is exactly the items that weren't.
    ours = s[s.ours & s.group.notna()]
    by = ["market", "group", "week_ending"]
    sib = ours[~ours.on_promo].groupby(by).agg(sib_n=("ok", "size"), sib_ok=("ok", "sum"), sib_hit=("third", "sum"),
                                               sib_loss=("dev", "sum"), sib_value=("value", "sum"))
    sib = sib.join(ours[ours.on_promo].groupby(by).size().rename("own_on"), how="outer")
    # Competitors in the segment: every one measurable.
    rival = s[~s.ours].groupby(["market", "segment", "week_ending"]).agg(
        rival_n=("ok", "size"), rival_ok=("ok", "sum"), rival_loss=("dev", "sum"), rival_base=("baseline", "sum"),
        rival_value=("value", "sum"))
    s = s[s.ours].sort_values(["brand", "segment", "market", "week_ending"], kind="stable").reset_index(drop=True)
    new_item = (s[["brand", "segment", "market"]] != s[["brand", "segment", "market"]].shift()).any(axis=1)
    s["run"] = (new_item | (s.on_promo != s.on_promo.shift())).cumsum()
    p = s[s.on_promo].join(sib, on=by).join(rival, on=["market", "segment", "week_ending"])
    p = p[~p.units.isna().groupby(p.run).transform("any")].reset_index(drop=True)
    p["extra"] = p.units - p.baseline
    own_week = (p.own_on == 1) & (p.sib_n > 0) & (p.sib_ok == p.sib_n) & (p.sib_hit == 0)
    comp_week = (p.rival_n > 0) & ~p.third & (p.rival_ok == p.rival_n)
    run, first = np.unique(p.run, return_index=True)
    at = np.searchsorted(run, p.run)
    total = lambda col, use: np.bincount(at[use], weights=p.loc[use, col].astype(float), minlength=len(run))     # noqa: E731
    everywhere = p.extra.notna()
    ev = p.loc[first, ["brand", "segment", "market", "week_ending", "group"]].rename(columns={"week_ending": "start"}).reset_index(drop=True)
    ev = ev.assign(weeks=np.bincount(at, minlength=len(run)), incremental=total("extra", everywhere),
                   inc_own=total("extra", own_week), own_loss=total("sib_loss", own_week), own_value=total("sib_value", own_week),
                   inc_comp=total("extra", comp_week), comp_loss=total("rival_loss", comp_week),
                   comp_baseline=total("rival_base", comp_week), comp_value=total("rival_value", comp_week))[EVENT_COLUMNS]
    own = {grp: _rate(g, "own_loss", "inc_own") for grp, g in ev[ev.group.notna()].groupby("group")}
    comp = {seg: _rate(g, "comp_loss", "inc_comp") for seg, g in ev.groupby("segment")}
    c = ev[ev.comp_baseline > 0]
    per_item = float(c.comp_loss.sum() / c.comp_baseline.sum()) if len(c) else 0.0
    # average shelf price of the units that switched, per segment (for the retailer's P&L)
    price = {seg: {"own": float(g.own_value.sum() / g.own_loss.sum()) if g.own_loss.sum() > 0 else np.nan,
                   "comp": float(g.comp_value.sum() / g.comp_loss.sum()) if g.comp_loss.sum() > 0 else np.nan}
             for seg, g in ev.groupby("segment")}
    out = {"events": ev, "groups": group, "own_rate": own, "competitor_rate": comp, "competitor_loss_per_item": per_item,
           "switched_price": price}
    _CACHE.clear()
    _CACHE[key] = out
    return out


def rates_for(segment: str) -> tuple[float, float]:
    """(own rate, competitor rate) to apply to one segment's events; rates outside 0-1 are clipped."""
    m = measure()
    own = m["own_rate"].get(m["groups"].get(segment, "-"), {"rate": 0.0})["rate"]
    comp = m["competitor_rate"].get(segment, {"rate": 0.0})["rate"]
    return float(np.clip(own, 0, 1)), float(np.clip(comp, 0, 1))


def summary() -> dict:
    m = measure()
    groups = ", ".join(company.settings().get("sibling_groups") or {}) or "the same segment, unless grouped in company.json"
    return {"own_rate": m["own_rate"], "competitor_rate": m["competitor_rate"],
            "competitor_loss_per_item": m["competitor_loss_per_item"], "events": int(len(m["events"])),
            "method": ("Each of our promo events against every other item's seasonal baseline in the same market and "
                       f"weeks. Own rate: our other items in the same group ({groups}). Competitor rate: "
                       "other brands in the same segment. Weeks where the losing item was on promo itself, or hit by a "
                       "third brand's promo, are skipped. Rates are the slope of losses on our extra units across "
                       "events, errors clustered by market.")}
