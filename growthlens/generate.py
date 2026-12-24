"""Synthetic demo data generator.

Builds one "true" weekly sales cube for a FICTIONAL Canadian bakery category,
then writes it out four ways, the way four different vendors would send it:

1. syndicated_market.csv   NielsenIQ-style: UPC x market x week
2. panel_brand.csv /       Numerator-style household panel: brand x region x
   panel_switching.csv     4-week period, plus a switching matrix
3. pos_store_weekly.csv    retailer POS: banner x store x UPC x week
4. shipments.xlsx          internal shipments: customer x SKU x week, in cases

Planted data problems (the Quality page should find every one):
- missing weeks:  syndicated, "Cedar Market - Atlantic", W/E 2025-08-09 and 2025-08-16
                  POS, Lakeshore Ontario, W/E 2025-12-27
- duplicate rows: POS, Northway Ontario, W/E 2026-06-13 sent twice
- UPC mismatch:   Lakeshore POS sends 11-digit UPCs (check digit dropped);
                  shipments contain SKU "MH-WHT-675-B", absent from the product master
- units vs cases: ValuMax ON shipments, W/E 2026-07-04 to 2026-07-25, keyed in units
- POS vs shipments disagreement: Lakeshore Quebec POS, W/E 2026-09-05 to 2026-10-03,
                  6 of 14 stores missing from the feed
- feed always off: Northway West POS has never included three of its stores (about 15% of
                  sales), so its POS runs low against shipments in every week
- outlier:        one POS row keyed with 100x the real quantity

Planted market patterns:
- promo spikes with a post-promo dip
- seasonality (buns peak in barbecue season; back-to-school bump for loaves)
- holiday weeks from the real provincial calendar (growthlens/calendar.py), each moving
  sales by its M5-measured effect on US food; buns gain a further 30% on summer long weekends
- weather: buns sell 2.5% more per °C above normal in warm-season weeks (real Open-Meteo
  history if `make weather` has run, otherwise the labelled synthetic stand-in)
- Maple Hearth list price increase of 7 % from W/E 2026-03-07
- private label ("Pantry Select") gaining share every week
- premium sourdough / ancient grains growing while white bread declines

Run:  python -m growthlens.generate
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import calendar, config, weather

rng = np.random.default_rng(config.SEED)


# --------------------------------------------------------------------------- products
def upc_check_digit(eleven: str) -> str:
    digits = [int(c) for c in eleven]
    odd = sum(digits[0::2]) * 3
    even = sum(digits[1::2])
    return str((10 - (odd + even) % 10) % 10)


def make_upc(mfr: str, item: int) -> str:
    eleven = f"0{mfr}{item:05d}"
    return eleven + upc_check_digit(eleven)


SEGMENTS = {
    # segment: (description, base price, base weekly units at size 1.0, units/case, yearly trend)
    "White Loaf":      ("White Sandwich Loaf 675g", 3.49, 2200, 12, -0.035),
    "Whole Wheat Loaf": ("100% Whole Wheat Loaf 675g", 3.69, 1500, 12, -0.015),
    "Multigrain Loaf": ("Multigrain Loaf 600g", 3.99, 1000, 12, 0.010),
    "Sourdough":       ("Sourdough Loaf 500g", 5.49, 600, 10, 0.060),
    "Ancient Grains":  ("Ancient Grains Loaf 550g", 5.79, 350, 10, 0.080),
    "Hamburger Buns":  ("Hamburger Buns 8 pk", 3.79, 900, 10, -0.010),
    "Hot Dog Buns":    ("Hot Dog Buns 8 pk", 3.79, 700, 10, -0.010),
    "Bagels":          ("Plain Bagels 6 pk", 4.49, 650, 8, 0.005),
    "English Muffins": ("English Muffins 6 pk", 3.99, 600, 12, 0.000),
}

BRANDS = {
    # brand: (manufacturer, mfr code, price index, strength, is_private_label)
    "Maple Hearth":  ("Maple Hearth Bakeries", "62345", 1.00, 1.00, False),
    "Hearthstone":   ("Maple Hearth Bakeries", "62345", 1.00, 0.55, False),
    "Sunfield":      ("Sunfield Baking Co.", "71234", 1.03, 1.10, False),
    "Prairie Oven":  ("Prairie Oven Ltd.", "58210", 0.97, 0.45, False),
    "Pantry Select": ("Private Label", "49999", 0.74, 0.55, True),
}

LINEUP = {
    "Maple Hearth": ["White Loaf", "Whole Wheat Loaf", "Multigrain Loaf", "Hamburger Buns",
                     "Hot Dog Buns", "Bagels", "English Muffins"],
    "Hearthstone": ["Sourdough", "Ancient Grains", "Multigrain Loaf"],
    "Sunfield": ["White Loaf", "Whole Wheat Loaf", "Multigrain Loaf", "Hamburger Buns",
                 "Hot Dog Buns", "Bagels", "English Muffins"],
    "Prairie Oven": ["White Loaf", "Whole Wheat Loaf", "Multigrain Loaf", "Sourdough"],
    "Pantry Select": ["White Loaf", "Whole Wheat Loaf", "Hamburger Buns", "Hot Dog Buns", "Bagels"],
}

SKU_CODE = {"White Loaf": "WHT-675", "Whole Wheat Loaf": "WW-675", "Multigrain Loaf": "MG-600",
            "Sourdough": "SD-500", "Ancient Grains": "ANC-550", "Hamburger Buns": "HB-8",
            "Hot Dog Buns": "HD-8", "Bagels": "BAG-6", "English Muffins": "EM-6"}


def build_products() -> pd.DataFrame:
    rows, item = [], 100
    for brand, segs in LINEUP.items():
        mfr, code, pidx, strength, pl = BRANDS[brand]
        for seg in segs:
            desc, price, base_units, upcase, trend = SEGMENTS[seg]
            item += 7
            is_ours = mfr == config.OUR_MANUFACTURER
            prefix = "MH" if brand == "Maple Hearth" else "HS"
            rows.append({
                "upc": make_upc(code, item),
                "sku": f"{prefix}-{SKU_CODE[seg]}" if is_ours else None,
                "description": f"{brand} {desc}",
                "brand": brand,
                "manufacturer": mfr,
                "segment": seg,
                "category": "Buns & Rolls" if "Buns" in seg else (
                    "Breakfast Bakery" if seg in ("Bagels", "English Muffins") else "Sliced Bread"),
                "units_per_case": upcase,
                "is_private_label": pl,
                "is_ours": is_ours,
                "base_price": round(price * pidx * (1.30 if brand == "Hearthstone" and seg == "Multigrain Loaf" else 1.0), 2),
            })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- geography
MARKETS = [
    # banner, region, size, number of stores, price index (banner), is discount
    ("Northway Grocers", "Ontario", 1.00, 30, 1.00),
    ("Northway Grocers", "Quebec", 0.60, 18, 1.00),
    ("Northway Grocers", "West", 0.80, 24, 1.01),
    ("Northway Grocers", "Atlantic", 0.30, 8, 1.02),
    ("Lakeshore Foods", "Ontario", 0.70, 20, 1.02),
    ("Lakeshore Foods", "Quebec", 0.50, 14, 1.01),
    ("ValuMax", "Ontario", 0.80, 22, 0.92),
    ("ValuMax", "West", 0.60, 16, 0.92),
    ("Cedar Market", "Quebec", 0.40, 12, 1.03),
    ("Cedar Market", "Atlantic", 0.35, 10, 1.03),
]
PROVINCE = {"Ontario": "ON", "Quebec": "QC", "West": "AB", "Atlantic": "NS"}


def market_name(banner: str, region: str) -> str:
    return f"{banner} - {region}"


# %ACV distribution targets. Default ~92; planted gaps create growth opportunities.
def acv_target(brand: str, seg: str, banner: str, region: str) -> float:
    base = 93.0
    if brand == "Pantry Select":
        base = 97.0
    if brand == "Hearthstone":
        base = 78.0 if region in ("Ontario", "West") else 46.0      # weak in Quebec / Atlantic
    if brand == "Prairie Oven":
        base = 88.0 if region == "West" else 35.0
    if brand == "Maple Hearth" and seg == "Bagels" and banner == "Cedar Market":
        base = 38.0
    if brand == "Maple Hearth" and seg == "English Muffins" and banner == "ValuMax":
        base = 24.0
    if brand == "Maple Hearth" and seg == "Multigrain Loaf" and banner == "Lakeshore Foods":
        base = 61.0
    return base


# --------------------------------------------------------------------------- calendar
def build_weeks() -> pd.DataFrame:
    end = pd.Timestamp(config.LAST_WEEK)
    weeks = pd.date_range(end=end, periods=config.N_WEEKS, freq="W-SAT")
    df = pd.DataFrame({"week_ending": weeks})
    df["week_idx"] = np.arange(len(df))
    df["year"] = df.week_ending.dt.year
    df["week_of_year"] = df.week_ending.dt.isocalendar().week.astype(int)
    df["period_4wk"] = df.week_idx // 4 + 1
    return df


BUNS_SUMMER_LONG_WEEKEND = 1.30      # on top of the general food effect. [Assumption]
BUNS_PER_DEGREE = 0.025              # +2.5% per °C above normal when the normal is >= 12 °C. [Assumption]


def seasonality(seg: str, weeks: pd.DataFrame, region: str, wx: pd.DataFrame | None = None) -> np.ndarray:
    """Seasonal curve x holiday weeks x weather for one segment in one region."""
    woy = weeks.week_of_year.values
    if "Buns" in seg:
        s = 1 + 0.45 * np.exp(-((woy - 28) / 7.0) ** 2)               # barbecue season, peak in July
    elif seg in ("Bagels", "English Muffins"):
        s = 1 + 0.08 * np.cos(2 * np.pi * (woy - 2) / 52)
    else:
        s = 1 + 0.05 * np.exp(-((woy - 36) / 2.5) ** 2)              # back to school
    t = calendar.holidays_table()
    t = t[(t.region == region) & t.week_ending.isin(weeks.week_ending)]
    pos = {d: i for i, d in enumerate(weeks.week_ending)}
    for r in t.itertuples():
        m = r.prior_multiplier
        if "Buns" in seg and r.summer_long_weekend:
            m *= BUNS_SUMMER_LONG_WEEKEND
        s[pos[r.week_ending]] *= m
    if wx is not None and "Buns" in seg:
        w = wx[wx.region == region].set_index("week_ending").reindex(weeks.week_ending)
        warm = (w.temp_normal_c >= 12).values
        s = s * np.where(warm, np.exp(BUNS_PER_DEGREE * w.temp_anomaly_c.fillna(0).values), 1.0)
    return s


# --------------------------------------------------------------------------- promotions
def promo_calendar(products: pd.DataFrame, weeks: pd.DataFrame) -> dict:
    """Promo events per (upc, banner). Same weeks across a banner's regions."""
    cal = {}
    n = len(weeks)
    for _, p in products.iterrows():
        for banner in sorted({m[0] for m in MARKETS}):
            if p.brand == "Pantry Select":
                gap = (14, 20)
            elif p.brand in ("Maple Hearth", "Sunfield"):
                gap = (5, 8)
            else:
                gap = (8, 12)
            w = int(rng.integers(1, gap[0]))
            flags = np.zeros(n)
            while w < n - 1:
                length = 2 if rng.random() < 0.3 else 1
                depth = float(rng.choice([0.20, 0.25, 0.30, 0.33]))
                if p.brand == "Pantry Select":
                    depth = 0.15
                flags[w:w + length] = depth
                w += length + int(rng.integers(*gap))
            cal[(p.upc, banner)] = flags
    return cal


# --------------------------------------------------------------------------- truth cube
def build_truth(products: pd.DataFrame, weeks: pd.DataFrame):
    cal = promo_calendar(products, weeks)
    n = len(weeks)
    t_years = weeks.week_idx.values / 52.0
    we = weeks.week_ending.values

    price_increase = {   # brand: (effective week ending, step)
        "Maple Hearth": ("2026-03-07", 0.07),
        "Hearthstone": ("2026-03-07", 0.04),
        "Sunfield": ("2026-05-02", 0.04),
        "Pantry Select": ("2026-01-03", 0.03),
        "Prairie Oven": ("2026-04-04", 0.03),
    }
    elasticity_reg = {"Sourdough": -0.9, "Ancient Grains": -0.8}
    acv_frame = {}
    rows = []
    wx, _ = weather.weekly_history()
    seas_cache = {}
    for _, p in products.iterrows():
        desc, _, base_units, _, trend = SEGMENTS[p.segment]
        mfr, _, _, strength, _ = BRANDS[p.brand]
        eff, step = price_increase[p.brand]
        price_step = np.where(we >= np.datetime64(eff), 1 + step, 1.0)
        e_reg = elasticity_reg.get(p.segment, -1.4)
        for banner, region, size, n_stores, bidx in MARKETS:
            if (p.segment, region) not in seas_cache:
                seas_cache[(p.segment, region)] = seasonality(p.segment, weeks, region, wx)
            seas = seas_cache[(p.segment, region)]
            reg_price = p.base_price * bidx * price_step
            reg_price = np.round(np.floor(reg_price * 10) / 10 + 0.09, 2)     # x.x9 endings
            depth = cal[(p.upc, banner)]
            promo_price = np.round(reg_price * (1 - depth), 2)
            actual_price = np.where(depth > 0, promo_price, reg_price)

            brand_strength = strength
            if p.brand == "Prairie Oven":
                brand_strength *= 2.6 if region == "West" else 0.6
            if p.brand == "Pantry Select":
                brand_strength *= 1.6 if banner == "ValuMax" else 1.0
                brand_strength = brand_strength * np.exp(0.22 * t_years)      # PL share gain
            if p.brand == "Maple Hearth":
                brand_strength = brand_strength * np.exp(-0.04 * t_years)

            target = acv_target(p.brand, p.segment, banner, region)
            acv = np.clip(target + rng.normal(0, 1.2, n).cumsum() * 0.15, 5, 99.5)
            if p.brand == "Hearthstone" and region == "Quebec":
                acv = np.clip(acv + np.linspace(0, 8, n), 5, 99.5)              # slow listing gains
            acv_frame[(p.upc, banner, region)] = acv

            promo_mult = np.where(depth > 0, (1 - depth) ** -2.6 * 1.12, 1.0)
            post = np.zeros(n)
            post[1:] = (depth[:-1] > 0) & (depth[1:] == 0)
            post_mult = np.where(post > 0, 0.82, 1.0)

            units = (base_units * size * brand_strength * np.exp(trend * t_years) * seas
                     * (acv / 100.0) * (reg_price / reg_price[0]) ** e_reg
                     * promo_mult * post_mult * rng.lognormal(0, 0.06, n))
            units = np.maximum(np.round(units), 0)
            rows.append(pd.DataFrame({
                "upc": p.upc, "banner": banner, "region": region, "promo_mult": promo_mult,
                "market": market_name(banner, region),
                "week_ending": we, "units": units,
                "dollars": np.round(units * actual_price, 2),
                "reg_price": reg_price, "actual_price": actual_price,
                "promo_depth": depth, "acv": np.round(acv, 1),
            }))
    truth = pd.concat(rows, ignore_index=True)
    truth = own_switching(truth, products)

    # Cross-brand cannibalization: a competitor on promo in the same segment and market
    # pulls 8 % from everyone else in that segment that week.
    seg = products.set_index("upc").segment
    truth["segment"] = truth.upc.map(seg)
    on_promo = truth[truth.promo_depth > 0].groupby(["market", "segment", "week_ending"]).upc.nunique()
    truth = truth.join(on_promo.rename("n_promo"), on=["market", "segment", "week_ending"])
    truth["n_promo"] = truth.n_promo.fillna(0)
    others = truth.n_promo - (truth.promo_depth > 0).astype(int)
    factor = 0.92 ** others.clip(lower=0)
    truth["units"] = np.round(truth.units * factor)
    truth["dollars"] = np.round(truth.units * truth.actual_price, 2)
    return truth.drop(columns=["n_promo", "segment", "promo_mult"]), acv_frame


OUR_BRANDS, SIBLING_GROUP = config.OUR_BRANDS, config.SIBLING_GROUP
OWN_SWITCH_RATE = 0.20     # share of a promoted item's extra units taken from our other items. [Assumption]


def own_switching(truth: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    """When one of our items is on promo, OWN_SWITCH_RATE of its extra units come out of our
    other items in the same sibling group, market and week, split by their normal size."""
    p = products.set_index("upc")
    t = truth.copy()
    t["group"] = t.upc.map(p.segment).map(SIBLING_GROUP)
    t["ours"] = t.upc.map(p.brand).isin(OUR_BRANDS)
    t["inc"] = np.where(t.ours & (t.promo_depth > 0), t.units * (1 - 1 / t.promo_mult), 0.0)
    loss = np.zeros(len(t))
    sub = t[t.ours & t.group.notna()]
    for _, g in sub.groupby(["market", "group", "week_ending"]):
        if g.inc.sum() <= 0 or len(g) < 2:
            continue
        for i, r in g[g.inc > 0].iterrows():
            others = g.drop(index=i)
            w = others.units / others.units.sum() if others.units.sum() > 0 else 0
            loss[others.index] += OWN_SWITCH_RATE * r.inc * w
    t["units"] = np.maximum(np.round(t.units - loss), 0)
    t["dollars"] = np.round(t.units * t.actual_price, 2)
    return t.drop(columns=["group", "ours", "inc"])


# --------------------------------------------------------------------------- writers
def write_syndicated(truth: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    p = products.set_index("upc")
    df = truth.copy()
    # syndicated data is projected: small multiplicative difference from POS reality
    df["Dollar Sales"] = np.round(df.dollars * rng.normal(1.0, 0.01, len(df)), 2)
    df["Unit Sales"] = np.round(df.units * df["Dollar Sales"] / df.dollars.replace(0, np.nan)).fillna(0)
    out = pd.DataFrame({
        "Market": df.market,
        "Product Description": df.upc.map(p.description).str.upper(),
        "UPC": df.upc,
        "Brand": df.upc.map(p.brand).str.upper(),
        "Manufacturer": df.upc.map(p.manufacturer).str.upper(),
        "Period Ending": "W/E " + pd.to_datetime(df.week_ending).dt.strftime("%m/%d/%y"),
        "Dollar Sales": df["Dollar Sales"],
        "Unit Sales": df["Unit Sales"].astype(int),
        "Avg Unit Price": np.round(df["Dollar Sales"] / df["Unit Sales"].replace(0, np.nan), 2),
        "%ACV Dist": df.acv,
        "Any Promo Flag": np.where(df.promo_depth > 0, "Y", "N"),
        "Base Unit Price": df.reg_price,
    })
    # PLANTED: two missing weeks for one market
    drop = (out.Market == "Cedar Market - Atlantic") & out["Period Ending"].isin(["W/E 08/09/25", "W/E 08/16/25"])
    out = out[~drop]
    out.to_csv(config.RAW_DIR / "syndicated_market.csv", index=False)
    return out


def write_pos(truth: pd.DataFrame, products: pd.DataFrame, acv_frame: dict) -> pd.DataFrame:
    ours = products[products.is_ours]
    frames = []
    store_master = []
    for banner, region, size, n_stores, _ in MARKETS:
        if banner not in ("Northway Grocers", "Lakeshore Foods"):
            continue                                    # only 2 retailers share POS with us
        prefix = "N" if banner.startswith("North") else "L"
        weights = rng.lognormal(0, 0.45, n_stores)
        weights = weights / weights.sum()
        stores = [f"{prefix}{PROVINCE[region]}{i:03d}" for i in range(1, n_stores + 1)]
        for s, w in zip(stores, weights):
            store_master.append({"banner": banner, "region": region, "store": s, "acv_weight": w})
        order = np.argsort(-weights)                    # big stores list items first
        for _, prod in ours.iterrows():
            t = truth[(truth.upc == prod.upc) & (truth.market == market_name(banner, region))]
            acv = acv_frame[(prod.upc, banner, region)].mean() / 100
            carried = np.zeros(n_stores, bool)
            cum = np.cumsum(weights[order])
            carried[order[cum <= acv + 1e-9]] = True
            carried[order[0]] = True
            cw = weights * carried
            share = cw / cw.sum()
            for s, sh, c in zip(stores, share, carried):
                if not c:
                    continue
                u = np.round(t.units.values * sh * rng.lognormal(0, 0.10, len(t)))
                frames.append(pd.DataFrame({
                    "BANNER": banner.upper(), "STORE_NBR": s, "PROVINCE": PROVINCE[region],
                    "ITEM_UPC": prod.upc, "WK_END_DT": pd.to_datetime(t.week_ending.values).strftime("%Y-%m-%d"),
                    "POS_QTY": u.astype(int), "POS_AMT": np.round(u * t.actual_price.values, 2),
                }))
    pos = pd.concat(frames, ignore_index=True)
    pd.DataFrame(store_master).to_csv(config.RAW_DIR / "store_master.csv", index=False)

    # PLANTED: Lakeshore drops the UPC check digit (11-digit codes)
    lk = pos.BANNER == "LAKESHORE FOODS"
    pos.loc[lk, "ITEM_UPC"] = pos.loc[lk, "ITEM_UPC"].str[:-1]
    # PLANTED: Lakeshore Quebec feed missing 6 stores for 5 weeks
    gap_weeks = pd.date_range("2026-09-05", "2026-10-03", freq="W-SAT").strftime("%Y-%m-%d")
    lost = [f"LQC{i:03d}" for i in (1, 3, 5, 8, 11, 13)]
    pos = pos[~(pos.WK_END_DT.isin(gap_weeks) & pos.STORE_NBR.isin(lost))]
    # PLANTED: Northway West POS has never sent three stores (the store master lists them)
    sm = pd.DataFrame(store_master)
    nw = sm[(sm.banner == "Northway Grocers") & (sm.region == "West")].set_index("store").acv_weight
    never, w = [], 0.0
    for i in (2, 7, 12, 17, 22, 5, 10, 15, 20):
        if w >= 0.13 or len(never) >= 3 and w >= 0.10:
            break
        s = f"NAB{i:03d}"
        never.append(s)
        w += float(nw[s])
    pos = pos[~pos.STORE_NBR.isin(never)]
    # PLANTED: Lakeshore Ontario missing one week. The "resent" file is saved as a Data hub demo:
    # same rows, a different vendor layout (new column names, US-style dates).
    resend = pos[(pos.BANNER == "LAKESHORE FOODS") & (pos.PROVINCE == "ON") & (pos.WK_END_DT == "2025-12-27")]
    config.SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"Retailer": resend.BANNER.str.title(), "Site #": resend.STORE_NBR, "Prov": resend.PROVINCE,
                  "Barcode": resend.ITEM_UPC, "Week End Date": pd.to_datetime(resend.WK_END_DT).dt.strftime("%m/%d/%Y"),
                  "Scan Units": resend.POS_QTY, "Scan Dollars": resend.POS_AMT}).to_csv(
        config.SAMPLE_DIR / "lakeshore_on_resend_2025-12-27.csv", index=False)
    pos = pos[~((pos.BANNER == "LAKESHORE FOODS") & (pos.PROVINCE == "ON") & (pos.WK_END_DT == "2025-12-27"))]
    # PLANTED: Northway Ontario week sent twice
    dup = pos[(pos.BANNER == "NORTHWAY GROCERS") & (pos.PROVINCE == "ON") & (pos.WK_END_DT == "2026-06-13")]
    pos = pd.concat([pos, dup], ignore_index=True)
    # PLANTED: one fat-finger quantity
    idx = pos[(pos.STORE_NBR == "NAB004") & (pos.WK_END_DT == "2026-02-14")].index[:1]
    pos.loc[idx, "POS_QTY"] = pos.loc[idx, "POS_QTY"] * 100
    pos.loc[idx, "POS_AMT"] = pos.loc[idx, "POS_AMT"] * 100
    pos = plant_out_of_stocks(pos, avoid_weeks={"2025-12-27", "2026-06-13", "2026-02-14", *gap_weeks})
    pos = pos.sort_values(["BANNER", "PROVINCE", "WK_END_DT", "STORE_NBR"]).reset_index(drop=True)
    pos.to_csv(config.RAW_DIR / "pos_store_weekly.csv", index=False)
    return pos


def plant_out_of_stocks(pos: pd.DataFrame, avoid_weeks: set) -> pd.DataFrame:
    """PLANTED: shelf outages in store POS. An empty shelf scans nothing, so the item's row is
    simply missing that week while the store still sends its other items; a near-empty shelf
    scans a fraction of normal. Uses its own random stream so the rest of the data is unchanged.
    The answer key goes to _generator_oos.csv (tests only)."""
    r = np.random.default_rng(config.SEED + 404)
    weeks = sorted(pos.WK_END_DT.unique())
    last = weeks[-1]

    def start(n: int, lo: int = 13, hi: int | None = None) -> int:
        """A run of n back-to-back weeks after the first quarter, before the latest week, clear of avoid_weeks."""
        hi = hi or len(weeks) - n - 1
        while True:
            i = int(r.integers(lo, hi))
            if not avoid_weeks & set(weeks[i:i + n]):
                return i
    pairs = pos[["BANNER", "STORE_NBR", "ITEM_UPC"]].drop_duplicates()
    sizes = pos.groupby(["STORE_NBR", "ITEM_UPC"]).POS_QTY.median()
    pairs = pairs[[sizes[(x.STORE_NBR, x.ITEM_UPC)] >= 8 for x in pairs.itertuples()]].reset_index(drop=True)
    pick = pairs.iloc[r.choice(len(pairs), 14, replace=False)].itertuples()
    plan = []                                                       # (pair, start index in ok_weeks, length, kind)
    for i, x in enumerate(pick):
        if i < 9:
            n = int(r.integers(1, 5))
            plan.append((x, start(n), n, "empty"))
        elif i < 12:
            n = int(r.integers(2, 4))
            plan.append((x, start(n), n, "low"))
        elif i == 12:                                               # chronic: three outages, months apart
            for lo, hi in ((55, 68), (72, 84), (88, 100)):     # all in the latest year
                n = int(r.integers(1, 3))
                plan.append((x, start(n, lo, hi), n, "empty"))
        else:                                                       # still out in the latest weeks
            plan.append((x, None, 2, "empty"))
    key = []
    for x, i0, n, kind in plan:
        wks = weeks[-n:] if i0 is None else weeks[i0:i0 + n]
        m = (pos.STORE_NBR == x.STORE_NBR) & (pos.ITEM_UPC == x.ITEM_UPC) & pos.WK_END_DT.isin(wks)
        lost = pos.loc[m]
        if kind == "empty":
            pos = pos[~m]
            lost_units = lost.POS_QTY.sum()
        else:
            kept = np.round(lost.POS_QTY * 0.15)
            lost_units = (lost.POS_QTY - kept).sum()
            pos.loc[m, "POS_AMT"] = np.round(pos.loc[m, "POS_AMT"] * kept / lost.POS_QTY.clip(lower=1), 2)
            pos.loc[m, "POS_QTY"] = kept.astype(int)
        key.append({"banner": x.BANNER, "store": x.STORE_NBR, "upc_as_sent": x.ITEM_UPC, "kind": kind,
                    "first_week": wks[0], "last_week": wks[-1], "weeks": len(wks),
                    "units_lost": int(lost_units), "still_out": wks[-1] == last})
    pd.DataFrame(key).to_csv(config.RAW_DIR / "_generator_oos.csv", index=False)   # tests only
    return pos


def write_shipments(truth: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    ours = products[products.is_ours].set_index("upc")
    t = truth[truth.upc.isin(ours.index)].copy()
    t["sku"] = t.upc.map(ours.sku)
    t["upcase"] = t.upc.map(ours.units_per_case)
    # DSD bread ships close to the sale week; returns (stales) make shipments run ~4 % high
    ship_units = t.units * rng.normal(1.04, 0.05, len(t))
    t["cases"] = np.maximum(np.round(ship_units / t.upcase), 0).astype(int)
    list_price = t.upc.map(ours.base_price) * (1 - config.ASSUMPTIONS["retailer_margin_pct"])
    t["net"] = np.round(t.cases * t.upcase * list_price, 2)
    out = pd.DataFrame({
        "Customer": t.banner.str.upper() + " DC " + t.region.map(PROVINCE),
        "SKU": t.sku,
        "Fiscal Week Ending": pd.to_datetime(t.week_ending).dt.date,
        "Cases Shipped": t.cases,
        "Net Sales $": t.net,
    }).reset_index(drop=True)
    # PLANTED: units keyed instead of cases for 4 weeks at one customer
    wk = pd.date_range("2026-07-04", "2026-07-25", freq="W-SAT").date
    m = (out.Customer == "VALUMAX DC ON") & out["Fiscal Week Ending"].isin(wk)
    out.loc[m, "Cases Shipped"] = out.loc[m, "Cases Shipped"] * out.loc[m, "SKU"].map(
        ours.reset_index().set_index("sku").units_per_case)
    # PLANTED: one DC uses a variant SKU code missing from the master
    m2 = (out.Customer == "CEDAR MARKET DC NS") & (out.SKU == "MH-WHT-675")
    out.loc[m2, "SKU"] = "MH-WHT-675-B"
    with pd.ExcelWriter(config.RAW_DIR / "shipments.xlsx") as xw:
        out.to_excel(xw, sheet_name="Shipments", index=False)
    return out


# Households in the tracked banners' trade areas. Fictional, sized so that panel $ ties back to
# the synthetic sales cube (households x penetration x buy rate = brand $).
HOUSEHOLDS = {"Ontario": 160_000, "Quebec": 105_000, "West": 130_000, "Atlantic": 28_000}
BUY_RATE_4WK = {"Maple Hearth": 9.2, "Hearthstone": 8.4, "Sunfield": 9.6, "Prairie Oven": 7.9, "Pantry Select": 8.1}
SPEND_PER_TRIP = {"Maple Hearth": 4.6, "Hearthstone": 6.1, "Sunfield": 4.7, "Prairie Oven": 4.4, "Pantry Select": 3.9}


def write_panel(truth: pd.DataFrame, products: pd.DataFrame, weeks: pd.DataFrame) -> None:
    brand = products.set_index("upc").brand
    t = truth.assign(brand=truth.upc.map(brand))
    t = t.merge(weeks[["week_ending", "period_4wk"]], on="week_ending")
    g = t.groupby(["brand", "region", "period_4wk"]).agg(
        dollars=("dollars", "sum"), period_end=("week_ending", "max")).reset_index()
    g["all_outlet"] = g.dollars * 1.35                    # tracked banners are ~74 % of all outlets
    trend = (g.period_4wk - 1) / 26
    br = g.brand.map(BUY_RATE_4WK) * np.where(g.brand == "Pantry Select", 1 + 0.10 * trend, 1.0)
    pen = g.all_outlet / (g.region.map(HOUSEHOLDS) * br)
    noise = rng.normal(1, 0.03, len(g))
    out = pd.DataFrame({
        "Brand": g.brand, "Geography": g.region,
        "Period": "P" + g.period_4wk.astype(str).str.zfill(2),
        "Period End Date": pd.to_datetime(g.period_end).dt.date,
        "Household Penetration %": np.round(pen * 100 * noise, 2),
        "Buy Rate $": np.round(br / noise, 2),
        "Trips per Buyer": np.round(br / g.brand.map(SPEND_PER_TRIP) / noise, 2),
        "Spend per Trip $": g.brand.map(SPEND_PER_TRIP),
        "Projected Buyers (000)": np.round(pen * noise * g.region.map(HOUSEHOLDS) / 1000, 1),
    })
    out.to_csv(config.RAW_DIR / "panel_brand.csv", index=False)

    # Switching: where each brand's lost volume went, prior 52 weeks vs latest 52 weeks.
    sw = {
        "Maple Hearth": {"Pantry Select": 0.47, "Sunfield": 0.24, "Hearthstone": 0.09, "Prairie Oven": 0.08, "Left category": 0.12},
        "Sunfield": {"Pantry Select": 0.41, "Maple Hearth": 0.27, "Prairie Oven": 0.10, "Hearthstone": 0.06, "Left category": 0.16},
        "Prairie Oven": {"Pantry Select": 0.33, "Maple Hearth": 0.26, "Sunfield": 0.27, "Hearthstone": 0.04, "Left category": 0.10},
        "Hearthstone": {"Maple Hearth": 0.31, "Sunfield": 0.22, "Pantry Select": 0.20, "Prairie Oven": 0.12, "Left category": 0.15},
        "Pantry Select": {"Maple Hearth": 0.34, "Sunfield": 0.36, "Prairie Oven": 0.12, "Hearthstone": 0.03, "Left category": 0.15},
    }
    rows = []
    for frm, tos in sw.items():
        for to, share in tos.items():
            rows.append({"Geography": "Total Canada", "Comparison": "Latest 52 wks vs prior 52 wks",
                         "From Brand": frm, "To Brand": to, "Share of Lost Volume %": round(share * 100, 1)})
    pd.DataFrame(rows).to_csv(config.RAW_DIR / "panel_switching.csv", index=False)


def write_product_master(products: pd.DataFrame) -> None:
    cols = ["upc", "sku", "description", "brand", "manufacturer", "segment", "category",
            "units_per_case", "is_private_label", "is_ours", "base_price"]
    products[cols].to_csv(config.RAW_DIR / "product_master.csv", index=False)


def main() -> None:
    if not config.IS_DEMO:
        raise SystemExit(f"{config.DATA_DIR} holds a real company's data; the demo generator won't write into it.")
    for d in (config.RAW_DIR, config.UPLOAD_DIR, config.MAPPING_DIR, config.RUNS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    products = build_products()
    weeks = build_weeks()
    truth, acv_frame = build_truth(products, weeks)
    wx, _ = weather.weekly_history()
    seas = pd.concat([pd.DataFrame({"segment": seg, "region": reg, "week_ending": weeks.week_ending,
                                    "seasonal_truth": seasonality(seg, weeks, reg, wx)})
                      for seg in SEGMENTS for reg in sorted({m[1] for m in MARKETS})])
    seas.to_csv(config.RAW_DIR / "_generator_season.csv", index=False)      # tests only
    write_product_master(products)
    syn = write_syndicated(truth, products)
    pos = write_pos(truth, products, acv_frame)
    shp = write_shipments(truth, products)
    write_panel(truth, products, weeks)
    # Ground truth for tests only (what a perfect pipeline should recover). Not loaded by the app.
    meta = {"label": config.SYNTHETIC_LABEL, "rows": {"syndicated": len(syn), "pos": len(pos), "shipments": len(shp)},
            "true_regular_elasticity": -1.4, "price_increase": {"brand": "Maple Hearth", "week": "2026-03-07", "step": 0.07},
            "own_switch_rate": OWN_SWITCH_RATE, "competitor_switch_per_item": 0.08,
            "buns_per_degree": BUNS_PER_DEGREE, "buns_summer_long_weekend": BUNS_SUMMER_LONG_WEEKEND,
            "weather_source": weather.weekly_history()[1]}
    (config.RAW_DIR / "_generator_truth.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta["rows"]))


if __name__ == "__main__":
    main()
