"""Calibrate promotion priors on real promotion data: dunnhumby's "Breakfast at the Frat".

The demo data has only single-week promotions and no store traffic, so two things stay as
assumptions until real promotion data is fitted:
  1. Multi-week lift: does a 2- or 3-week promotion keep its first week's lift?
  2. Traffic: does a promotion bring extra sales in the store's other categories?
This module measures both, plus how lift differs with a sale tag (feature) or an in-store
display, and writes them to growthlens/priors/promo_priors.json (with a readable summary in
promo_calibration.md beside it; both ignored by git). The planner and the
retailer's P&L read that file; without it they keep the old assumptions (the lift holds each
week, no traffic), so the demo numbers don't change until you fit it.

Data: "Breakfast at the Frat" from dunnhumby's Source Files page (free, but you accept their
terms to download it, so the files aren't in this repo). It has unit sales, households, visits
and spend by product, store and week, with base and shelf price and promotion flags.
[Unknown] the exact column names: load() matches them by name, case-insensitively, against the
aliases below and says which are missing.

[Assumption] It is US grocery data (cereal, snacks, frozen pizza, oral care), not Canadian
bread. Like the M5 calibration, it calibrates how promotions behave, not bakery-specific sizes.

Run:  python -m growthlens.frat /path/to/folder-or-workbook      (or: make frat FRAT=/path)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from . import config

OUT_JSON = Path(__file__).with_name("priors") / "promo_priors.json"
OUT_MD = Path(__file__).with_name("priors") / "promo_calibration.md"
# Both outputs are kept out of git (.gitignore): dunnhumby's terms don't say whether derived numbers
# may be published, so they stay on this machine unless you choose to commit them.

# our name -> names the source may use (compared upper-case, spaces and dashes as underscores)
ALIASES = {
    "week": ["WEEK_END_DATE", "WEEK_ENDING", "WEEK", "WEEK_END"],
    "store": ["STORE_NUM", "STORE_ID", "STORE", "STORE_NBR"],
    "upc": ["UPC", "PRODUCT_ID", "PRODUCT"],
    "units": ["UNITS", "QUANTITY", "QTY"],
    "visits": ["VISITS", "BASKETS"],
    "spend": ["SPEND", "DOLLARS", "SALES"],
    "price": ["PRICE", "SHELF_PRICE"],
    "base_price": ["BASE_PRICE", "BASEPRICE", "REGULAR_PRICE"],
    "feature": ["FEATURE", "SALE_TAG", "MAILER"],
    "display": ["DISPLAY", "IN_STORE_DISPLAY"],
    "category": ["CATEGORY", "CATEGORY_DESC", "SUB_CATEGORY"],
}
NEEDED = ["week", "store", "upc", "units", "price", "base_price"]
PROMO_DISCOUNT = 0.05          # a shelf price 5% or more under base price counts as a price promotion
BASE_WINDOW = 8                # clean weeks in the baseline, as in the app
MAX_RUN = 3                    # the planner's longest event


def _norm(c: str) -> str:
    return str(c).strip().upper().replace(" ", "_").replace("-", "_")


def _rename(df: pd.DataFrame) -> pd.DataFrame:
    have = {_norm(c): c for c in df.columns}
    out = {}
    for ours, names in ALIASES.items():
        for n in names:
            if n in have and have[n] not in out:
                out[have[n]] = ours
                break
    return df.rename(columns=out)[list(dict.fromkeys(out.values()))]


_KNOWN = {n for names in ALIASES.values() for n in names}


def _header_fixed(t: pd.DataFrame) -> pd.DataFrame:
    """Sheets often have a title row or two above the column names: use the first of the top ten
    rows with at least two known names as the header."""
    if sum(_norm(c) in _KNOWN for c in t.columns) >= 2:
        return t
    for i in range(min(10, len(t))):
        row = [_norm(v) for v in t.iloc[i].tolist()]
        if sum(v in _KNOWN for v in row) >= 2:
            out = t.iloc[i + 1:].copy()
            out.columns = [str(v) for v in t.iloc[i].tolist()]
            out = out.loc[:, [c not in ("nan", "None") for c in out.columns]]
            return out.infer_objects()
    return t


def load(path: str | Path) -> pd.DataFrame:
    """One row per store x product x week, with its category if a product table is there.
    Takes a folder of CSV or Excel files, or one Excel workbook with a sheet per table."""
    path = Path(path)
    if path.is_dir():
        tables = []
        for f in sorted(path.iterdir()):
            if f.suffix.lower() == ".csv":
                tables.append(pd.read_csv(f))
            elif f.suffix.lower() in (".xlsx", ".xls"):
                tables.extend(pd.read_excel(f, sheet_name=None).values())
    else:
        tables = list(pd.read_excel(path, sheet_name=None).values()) if path.suffix.lower() in (".xlsx", ".xls") \
            else [pd.read_csv(path)]
    tables = [_rename(_header_fixed(t)) for t in tables]
    tx = max((t for t in tables if {"units", "week"} <= set(t.columns)), key=len, default=None)
    if tx is None:
        raise ValueError("No table with weekly unit sales found (looked for columns like WEEK_END_DATE and UNITS)")
    missing = [c for c in NEEDED if c not in tx.columns]
    if missing:
        raise ValueError(f"Transactions table lacks {missing}; it has {sorted(tx.columns)}. Add the names to ALIASES.")
    if "category" not in tx.columns:
        prod = next((t for t in tables if {"upc", "category"} <= set(t.columns) and "units" not in t.columns), None)
        if prod is not None:
            tx = tx.merge(prod[["upc", "category"]].drop_duplicates("upc"), on="upc", how="left")
    for c in ("units", "visits", "spend", "price", "base_price"):
        if c in tx:
            tx[c] = pd.to_numeric(tx[c], errors="coerce")
    tx["week"] = pd.to_datetime(tx["week"], errors="coerce")
    for c in ("feature", "display"):
        tx[c] = pd.to_numeric(tx[c], errors="coerce").fillna(0).astype(bool) if c in tx else False
    tx["category"] = tx["category"].fillna("unknown").astype(str) if "category" in tx else "all"
    if "spend" not in tx:
        tx["spend"] = tx.units * tx.price
    return tx.dropna(subset=["week", "units", "price", "base_price"])


def _panel(tx: pd.DataFrame) -> pd.DataFrame:
    """Weekly series per store x product on a full calendar, with promo flags and a baseline:
    median of the last BASE_WINDOW clean weeks (no promo, not the week after one)."""
    tx = tx.groupby(["store", "upc", "week"], as_index=False).agg(
        units=("units", "sum"), spend=("spend", "sum"), price=("price", "mean"), base_price=("base_price", "mean"),
        feature=("feature", "max"), display=("display", "max"), category=("category", "first"))
    tx["depth"] = (1 - tx.price / tx.base_price).clip(lower=0)
    tx["promo"] = (tx.depth >= PROMO_DISCOUNT) | tx.feature | tx.display
    out = []
    for _, g in tx.sort_values("week").groupby(["store", "upc"]):
        g = g.set_index("week").asfreq("7D").reset_index()
        g[["store", "upc", "category"]] = g[["store", "upc", "category"]].ffill().bfill()
        for c in ("promo", "feature", "display"):
            g[c] = g[c].astype("boolean").fillna(False).astype(bool)
        after = g.promo.shift(1, fill_value=False) & ~g.promo
        clean = ~g.promo & ~after & g.units.notna()
        g["baseline"] = g.units.where(clean).shift(1).rolling(BASE_WINDOW * 3, min_periods=4) \
            .apply(lambda x: np.nanmedian(x[~np.isnan(x)][-BASE_WINDOW:]), raw=True)
        out.append(g)
    return pd.concat(out, ignore_index=True)


def multi_week(p: pd.DataFrame) -> dict:
    """For runs of 2-3 promo weeks at a steady discount, each week's lift as a share of the first
    week's, against the baseline from before the run. Median and a 95% range over runs (bootstrap)."""
    rows = []
    for _, g in p.groupby(["store", "upc"]):
        promo, run = g.promo.to_numpy(), []
        for i in range(len(g) + 1):
            if i < len(g) and promo[i]:
                run.append(i)
                continue
            if 2 <= len(run) <= MAX_RUN:
                r = g.iloc[run]
                base = r.baseline.iloc[0]
                if np.isfinite(base) and base > 0 and r.units.notna().all() and r.depth.max() - r.depth.min() <= 0.05:
                    lift = r.units.to_numpy() / base - 1
                    if lift[0] > 0.1:
                        rows.append({"weeks": len(run), **{f"w{k + 1}": lift[k] / lift[0] for k in range(len(run))}})
            run = []
    d = pd.DataFrame(rows)
    out = {"runs": int(len(d)), "week_share": [1.0]}
    rng = np.random.default_rng(7)
    for k in (2, 3):
        col = d.get(f"w{k}")
        v = col.dropna().to_numpy() if col is not None else np.array([])
        if len(v) < 20:
            out["week_share"].append(None)
            continue
        boots = [np.median(rng.choice(v, len(v))) for _ in range(500)]
        out["week_share"].append(float(np.median(v)))
        out[f"week{k}_range"] = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]
        out[f"week{k}_runs"] = int(len(v))
    return out


def by_support(p: pd.DataFrame) -> dict:
    """Median first-week lift by kind of support: price cut only, sale tag, display, both."""
    w = p[p.promo & p.baseline.gt(0) & p.units.notna() & ~p.promo.shift(1, fill_value=False)].copy()
    w["lift"] = w.units / w.baseline - 1
    w["kind"] = np.select([w.feature & w.display, w.display, w.feature], ["tag and display", "display", "sale tag"],
                          "price cut only")
    return {k: {"median_lift": float(g.lift.median()), "events": int(len(g)), "median_depth": float(g.depth.median())}
            for k, g in w.groupby("kind")}


def traffic(p: pd.DataFrame) -> dict:
    """Do the store's other categories sell more when a category is on promotion? Per store, week
    and category: log of the other categories' spend, on whether this category had a promo that
    week, with store x category and week effects (so chain-wide ads and seasons drop out).
    Reported as extra other-category spend per extra dollar of the promoted category's spend."""
    cats = p.category.nunique()
    if cats < 2:
        return {"note": "Needs at least two categories", "halo_per_extra_dollar": None}
    sw = p.groupby(["store", "week", "category"], as_index=False).agg(
        spend=("spend", "sum"), promo=("promo", "mean"), base=("baseline", "sum"), units=("units", "sum"))
    tot = sw.groupby(["store", "week"]).spend.transform("sum")
    sw["other"] = tot - sw.spend
    sw["promo_any"] = (sw.promo > 0.2).astype(int)                 # a fifth of the category's items on promo
    # the other categories' own promotions raise their spend too: control for how many were on promo
    n_on = sw.groupby(["store", "week"]).promo_any.transform("sum")
    sw["promo_others"] = (n_on - sw.promo_any) / (cats - 1)
    sw = sw[(sw.other > 0) & (sw.spend > 0)].copy()
    sw["sc"] = sw.store.astype(str) + "|" + sw.category.astype(str)
    sw["wk"] = sw.week.dt.strftime("%Y%m%d")
    fit = lambda y: smf.ols(f"np.log({y}) ~ promo_any + promo_others + C(sc) + C(wk)", sw).fit(  # noqa: E731
        cov_type="cluster", cov_kwds={"groups": sw.wk.astype("category").cat.codes})
    o, s = fit("other"), fit("spend")
    b_o, b_s = o.params["promo_any"], s.params["promo_any"]
    ci = o.conf_int().loc["promo_any"]
    base_other, base_own = sw.loc[sw.promo_any == 0, "other"].median(), sw.loc[sw.promo_any == 0, "spend"].median()
    extra_other, extra_own = base_other * np.expm1(b_o), base_own * np.expm1(b_s)
    return {"other_categories_pct": float(np.expm1(b_o)), "other_categories_range": [float(np.expm1(ci[0])), float(np.expm1(ci[1]))],
            "promoted_category_pct": float(np.expm1(b_s)),
            "halo_per_extra_dollar": float(extra_other / extra_own) if extra_own > 0 else None,
            "store_weeks": int(len(sw)), "categories": int(cats)}


def calibrate(tx: pd.DataFrame, source: str = "dunnhumby Breakfast at the Frat") -> dict:
    p = _panel(tx)
    return {"source": source, "weeks": [str(tx.week.min().date()), str(tx.week.max().date())],
            "stores": int(tx.store.nunique()), "products": int(tx.upc.nunique()),
            "multi_week": multi_week(p), "by_support": by_support(p), "traffic": traffic(p)}


def write(res: dict) -> None:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(res, indent=2))
    mw, tr = res["multi_week"], res["traffic"]
    share = ", ".join(f"week {k + 1}: {v:.0%}" if v is not None else f"week {k + 1}: too few runs"
                      for k, v in enumerate(mw["week_share"]))
    lines = [f"# Promotion calibration ({res['source']})", "",
             "_Derived numbers only; the source files stay outside the repo. Labels: [Confirmed] measured here, "
             "[Assumption], [Unknown]._", "",
             f"{res['stores']} stores, {res['products']} products, weeks {res['weeks'][0]} to {res['weeks'][1]}.", "",
             "## Multi-week promotions", "",
             f"[Confirmed] Each week's lift as a share of the first week's, over {mw['runs']} runs of 2-3 weeks at a steady "
             f"discount: {share}. The planner now uses these instead of assuming the lift holds.", "",
             "## Kind of support", "", "| Support | Median first-week lift | Events | Median discount |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['median_lift']:.0%} | {v['events']} | {v['median_depth']:.0%} |" for k, v in res["by_support"].items()]
    lines += ["", "## Store traffic", ""]
    if tr.get("halo_per_extra_dollar") is None:
        lines.append(f"[Unknown] {tr.get('note', 'Not measured')}.")
    elif tr["halo_per_extra_dollar"] <= 0 or tr["other_categories_range"][0] <= 0:
        lo, hi = tr["other_categories_range"]
        lines.append(f"[Confirmed] No traffic lift found. In a store-week when a category is on promotion, the other "
                     f"categories sell {tr['other_categories_pct']:+.1%} (95% range {lo:+.1%} to {hi:+.1%}) against the same "
                     f"store and week pattern, while the promoted category sells {tr['promoted_category_pct']:+.1%}. "
                     "The retailer's P&L therefore counts no extra sales in other aisles, as before.")
        lines.append("")
        lines.append("[Assumption] A negative effect isn't carried over to bread: these categories aren't the whole store, "
                     "and the cause isn't known (shoppers' budgets, or limited flyer space going to one category at a "
                     "time, would both look like this).")
    else:
        lo, hi = tr["other_categories_range"]
        lines.append(f"[Confirmed] In a store-week when a category is on promotion, the other categories sell "
                     f"{tr['other_categories_pct']:+.1%} (95% range {lo:+.1%} to {hi:+.1%}) against the same store and week "
                     f"pattern, about ${tr['halo_per_extra_dollar']:.2f} of other spend per extra dollar of the promoted "
                     f"category. The retailer's P&L counts its margin on that spend.")
    lines += ["", "[Assumption] US grocery categories, not Canadian bread: these calibrate how promotions behave, "
              "not bakery-specific sizes. [Assumption] Week effects remove chain-wide ads and seasons, but not a "
              "store's own events."]
    OUT_MD.write_text("\n".join(lines) + "\n")


def priors() -> dict:
    """What the planner and the retailer's P&L use: the fitted file if there is one, else the old assumptions."""
    d = {"week_share": [1.0, 1.0, 1.0], "halo_per_extra_dollar": 0.0, "source": "assumption (no promotion data fitted)"}
    if OUT_JSON.exists():
        r = json.loads(OUT_JSON.read_text())
        ws = r["multi_week"]["week_share"]
        d["week_share"] = [w if w is not None else d["week_share"][i] for i, w in enumerate((ws + [None] * 3)[:3])]
        d["halo_per_extra_dollar"] = max(r["traffic"].get("halo_per_extra_dollar") or 0.0, 0.0)
        d["source"] = r["source"]
    return d


def main(argv: list[str]) -> None:
    if not argv:
        raise SystemExit(__doc__)
    res = calibrate(load(argv[0]))
    write(res)
    print(json.dumps({k: res[k] for k in ("multi_week", "traffic")}, indent=2))
    print(f"Wrote {OUT_JSON} and {OUT_MD}")


if __name__ == "__main__":
    main(sys.argv[1:])
