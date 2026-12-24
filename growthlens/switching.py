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
from .db import connect, one_at_a_time, promo_series

_CACHE: dict = {}
EVENT_COLUMNS = ["brand", "segment", "market", "start", "weeks", "group", "incremental", "inc_own", "own_loss",
                 "inc_comp", "comp_loss", "comp_baseline", "comp_value", "own_value"]


def _series() -> pd.DataFrame:
    """Weekly units, seasonal baseline and promo flags for every brand x segment x market."""
    con = connect(read_only=True)
    try:
        combos = con.execute("SELECT brand, segment, market, bool_or(is_ours) FROM v_sales GROUP BY 1, 2, 3").fetchall()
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
    key = config.DB_PATH.stat().st_mtime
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
    # a week where a brand other than ours promoted in a segment: every item there is hit by it
    third = set(map(tuple, s[~s.ours & s.on_promo][["market", "segment", "week_ending"]].values))
    own_on = s[s.ours & s.on_promo].groupby(["market", "group", "week_ending"]).size()
    rows = []
    for (brand, seg, market), g in s[s.ours].groupby(["brand", "segment", "market"]):
        g = g.reset_index(drop=True)
        grp = group.get(seg)
        sibs = s[(s.market == market) & s.ours & (s.group == grp) & ~((s.brand == brand) & (s.segment == seg))] \
            if grp else s.iloc[0:0]
        comps = s[(s.market == market) & ~s.ours & (s.segment == seg)]
        run = (g.on_promo != g.on_promo.shift()).cumsum()
        for _, ev in g[g.on_promo].groupby(run[g.on_promo]):
            if ev.units.isna().any():
                continue
            r = {"brand": brand, "segment": seg, "market": market, "start": ev.week_ending.iloc[0],
                 "weeks": len(ev), "group": grp, "incremental": float((ev.units - ev.baseline).sum()),
                 "inc_own": 0.0, "own_loss": 0.0, "inc_comp": 0.0, "comp_loss": 0.0, "comp_baseline": 0.0,
                 "comp_value": 0.0, "own_value": 0.0}
            for w, u, b in zip(ev.week_ending, ev.units, ev.baseline):
                # own siblings: count the week only if every sibling is measurable and we're the only own promo
                sw = sibs[sibs.week_ending == w]
                if len(sw) and own_on.get((market, grp, w), 0) == 1 and sw.pipe(lambda x: (ok[x.index] & ~x.on_promo).all()) \
                        and not any((market, sg, w) in third for sg in sw.segment):
                    r["inc_own"] += u - b
                    r["own_loss"] += float(sw.dev.sum())
                    r["own_value"] += float((sw.dev * sw.base_price).sum())
                # competitors in the segment: only if no third brand promoted
                cw = comps[comps.week_ending == w]
                if len(cw) and (market, seg, w) not in third and ok[cw.index].all():
                    r["inc_comp"] += u - b
                    r["comp_loss"] += float(cw.dev.sum())
                    r["comp_baseline"] += float(cw.baseline.sum())
                    r["comp_value"] += float((cw.dev * cw.base_price).sum())
            rows.append(r)
    ev = pd.DataFrame(rows, columns=EVENT_COLUMNS)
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
