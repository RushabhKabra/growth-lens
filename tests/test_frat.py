"""Promotion calibration (growthlens/frat.py) on data in the "Breakfast at the Frat" layout with
known answers planted: week 2 keeps 70% of week 1's lift, week 3 keeps 50%, and a promoted
category lifts the store's other categories by 4%."""
import numpy as np
import pandas as pd
import pytest

from growthlens import frat

SHARE, HALO = [1.0, 0.7, 0.5], 0.04


def fake(stores=24, weeks=104, seed=3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cats = {"CEREAL": [1, 2, 3], "SNACKS": [4, 5, 6], "PIZZA": [7, 8, 9]}
    wk = pd.date_range("2009-01-17", periods=weeks, freq="7D")
    rows = []
    for s in range(stores):
        # category promotions: runs of 1-3 weeks, at least 6 weeks apart
        plan = {}
        for c in cats:
            t = int(rng.integers(8, 14))
            while t < weeks - 3:
                n, d = int(rng.integers(1, 4)), float(rng.choice([0.2, 0.25, 0.3]))
                feat = bool(rng.random() < 0.4)
                for k in range(n):
                    plan[(c, t + k)] = (k, d, feat)
                t += n + int(rng.integers(7, 12))
        for c, upcs in cats.items():
            for u in upcs:
                level = rng.uniform(30, 80)
                for i, w in enumerate(wk):
                    others_on = sum((o, i) in plan for o in cats if o != c)
                    base = level * (1 + HALO) ** others_on
                    if (c, i) in plan:
                        k, d, feat = plan[(c, i)]
                        lift1 = 4 * d * (1.5 if feat else 1.0)
                        mu, price, f = base * (1 + lift1 * SHARE[k]), 3.0 * (1 - d), feat
                    else:
                        after = (c, i - 1) in plan
                        mu, price, f = base * (0.85 if after else 1.0), 3.0, False
                    units = max(rng.normal(mu, 0.05 * mu), 0)
                    rows.append({"WEEK_END_DATE": w, "STORE_NUM": s, "UPC": u, "UNITS": round(units),
                                 "VISITS": round(units * 0.9), "SPEND": units * price, "PRICE": price,
                                 "BASE_PRICE": 3.0, "FEATURE": int(f), "DISPLAY": 0, "TPR_ONLY": int(not f),
                                 "CATEGORY": c})
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    folder = tmp_path_factory.mktemp("frat")
    df = fake()
    df.drop(columns="CATEGORY").to_csv(folder / "transactions.csv", index=False)
    df[["UPC", "CATEGORY"]].drop_duplicates().assign(DESCRIPTION="x").to_csv(folder / "products.csv", index=False)
    return frat.calibrate(frat.load(folder))


def test_load_matches_columns_and_names_what_is_missing(tmp_path):
    pd.DataFrame({"WEEK_END_DATE": ["2009-01-17"], "UNITS": [1]}).to_csv(tmp_path / "t.csv", index=False)
    with pytest.raises(ValueError, match="lacks"):
        frat.load(tmp_path)


def test_recovers_how_lift_fades_over_a_multi_week_promotion(result):
    mw = result["multi_week"]
    assert mw["week_share"][1] == pytest.approx(0.7, abs=0.06)
    assert mw["week_share"][2] == pytest.approx(0.5, abs=0.06)
    assert mw["week2_range"][0] < mw["week_share"][1] < mw["week2_range"][1]


def test_recovers_the_traffic_lift_in_other_categories(result):
    tr = result["traffic"]
    assert tr["other_categories_pct"] == pytest.approx(HALO, abs=0.015)
    assert tr["other_categories_range"][0] > 0
    assert tr["halo_per_extra_dollar"] > 0


def test_sale_tags_show_a_bigger_lift_than_price_cuts_alone(result):
    s = result["by_support"]
    assert s["sale tag"]["median_lift"] > s["price cut only"]["median_lift"] * 1.3


def test_without_a_fitted_file_the_old_assumptions_stay(monkeypatch, tmp_path):
    monkeypatch.setattr(frat, "OUT_JSON", tmp_path / "none.json")
    assert frat.priors() == {"week_share": [1.0, 1.0, 1.0], "halo_per_extra_dollar": 0.0,
                             "source": "assumption (no promotion data fitted)"}


def test_a_fitted_file_feeds_the_priors(monkeypatch, tmp_path, result):
    monkeypatch.setattr(frat, "OUT_JSON", tmp_path / "p.json")
    monkeypatch.setattr(frat, "OUT_MD", tmp_path / "p.md")
    frat.write(result)
    p = frat.priors()
    assert p["week_share"][1] == pytest.approx(result["multi_week"]["week_share"][1])
    assert p["halo_per_extra_dollar"] == pytest.approx(result["traffic"]["halo_per_extra_dollar"])
    assert "Multi-week" in (tmp_path / "p.md").read_text()


def test_retailer_gain_counts_other_aisles_by_hand():
    from growthlens import metrics
    base = metrics.retailer_gain(150, 20, 250, 1.0, 4.0, 0.30, 0.25, [(30, 3.0)])
    halo = metrics.retailer_gain(150, 20, 250, 1.0, 4.0, 0.30, 0.25, [(30, 3.0)], halo_per_extra_dollar=0.2)
    # 0.2 x 150 extra units x $3 promo price x 30% margin = $27
    assert halo["retailer_gain"] - base["retailer_gain"] == pytest.approx(27.0)


def test_planner_uses_the_fitted_week_shares(monkeypatch):
    from growthlens import planner
    curve = {"a": 0.1, "b": -2.6, "dip_pct": 0.0}
    args = ([100.0] * 10, curve, 4.0, 1.0, 0.0, 0.0, 4.0, 4.0,
            {"retailer_margin_pct": 0.3, "promo_fixed_fee": 0.0})
    monkeypatch.setattr(planner, "LENGTHS", [3])
    monkeypatch.setattr(planner, "DEPTHS", [0.25])
    monkeypatch.setattr(frat, "priors", lambda: {"week_share": [1.0, 1.0, 1.0], "halo_per_extra_dollar": 0.0})
    held = planner._candidates(*args)[0]
    monkeypatch.setattr(frat, "priors", lambda: {"week_share": [1.0, 0.7, 0.5], "halo_per_extra_dollar": 0.0})
    faded = planner._candidates(*args)[0]
    assert faded["incremental"] == pytest.approx(held["incremental"] * (1 + 0.7 + 0.5) / 3)
    assert faded["units"] == pytest.approx(300 + faded["incremental"])


def test_load_finds_column_names_under_a_title_row(tmp_path):
    df = fake(stores=2, weeks=20)
    with pd.ExcelWriter(tmp_path / "book.xlsx") as xw:
        df.drop(columns="CATEGORY").to_excel(xw, sheet_name="Transactions", index=False, startrow=1)
        df[["UPC", "CATEGORY"]].drop_duplicates().to_excel(xw, sheet_name="Products", index=False, startrow=1)
    tx = frat.load(tmp_path / "book.xlsx")
    assert {"week", "store", "upc", "units", "price", "base_price", "category"} <= set(tx.columns)
    assert len(tx) == len(df) and tx.units.dtype.kind in "if" and set(tx.category) == {"CEREAL", "SNACKS", "PIZZA"}


def test_an_empty_plan_stays_well_formed_and_exports(monkeypatch):
    """With lift fading fast enough, no event may leave both sides ahead: the plan is empty but
    keeps its columns, and the Power BI export still writes a readable plan table."""
    from growthlens import planner, powerbi
    monkeypatch.setattr(frat, "priors", lambda: {"week_share": [1.0, 0.0, 0.0], "halo_per_extra_dollar": 0.0,
                                                  "source": "test"})
    monkeypatch.setattr(planner, "LENGTHS", [2, 3])
    planner._CACHE.clear()
    p = planner.plan(2027, {"promo_fixed_fee": 5000.0})
    assert p["summary"]["slots"] == 0 and p["slots"] == [] and p["promo_priors"]["source"] == "test"
    assert all(lv["break_even_fee"] < 5000 for lv in p["levers"])
    out = powerbi._results()["FactPromoPlan"]
    assert len(out) == 0 and {"Brand", "JointValue"} <= set(out.columns)
    planner._CACHE.clear()
