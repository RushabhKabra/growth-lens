"""The promo planner: response curves, the both-sides rule, and the plan's constraints."""
import numpy as np
import pandas as pd
import pytest

from growthlens import analytics, frat, metrics, planner


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:                   # the assumptions, not a local fitted file
        mp.setattr(frat, "OUT_JSON", tmp_path_factory.mktemp("p") / "none.json")
        return planner.plan(2027)


def test_response_curve_recovers_the_planted_one():
    c = planner.response_curves()["Hamburger Buns"]
    assert c["b"] == pytest.approx(-2.6, abs=0.3)          # generator: (1 - d)^-2.6
    assert c["a"] == pytest.approx(np.log(1.12), abs=0.08)  # x 1.12 for display and feature


def test_vectorised_candidates_match_the_money_functions():
    a = analytics.assumptions(None)
    curve = {"a": 0.1, "b": -2.5, "dip_pct": 0.2}
    base = np.array([300.0, 320, 310, 305, 330, 340])
    price, own, comp, p_own, p_comp = 3.79, 0.2, 0.08, 3.6, 3.5
    m = price * (1 - a["retailer_margin_pct"]) * a["gross_margin_pct"]
    c = planner._candidates(base, curve, price, m, own, comp, p_own, p_comp, a)[0]
    ours = metrics.promo_roi(c["incremental"], c["dip_units"], c["units"], c["discount_per_unit"], m,
                             a["promo_fixed_fee"], 0.0, own)
    ret = metrics.retailer_gain(c["incremental"], c["dip_units"], c["units"], c["discount_per_unit"], price,
                                a["retailer_margin_pct"], 0.0, [(c["incremental"] * own, p_own), (c["incremental"] * comp, p_comp)])
    joint = ours["incremental_margin"] + ret["retailer_category_margin"] - c["units"] * c["discount_per_unit"] - a["promo_fixed_fee"]
    assert c["joint_value"] == pytest.approx(joint)
    assert c["f_us"] == pytest.approx(ours["breakeven_funded_pct"])
    assert c["f_retailer"] == pytest.approx(ret["retailer_breakeven_funded_pct"])


def test_every_planned_event_leaves_both_sides_ahead(plan):
    slots = pd.DataFrame(plan["slots"])
    assert len(slots) > 0
    assert (slots.our_margin > 0).all() and (slots.retailer_gain > 0).all()
    assert np.allclose(slots.our_margin, slots.retailer_gain)            # the middle of the range splits evenly
    assert ((slots.f_retailer <= slots.fair_funded_pct) & (slots.fair_funded_pct <= slots.f_us)).all()


def test_plan_respects_cap_and_spacing(plan):
    slots = pd.DataFrame(plan["slots"])
    for _, g in slots.groupby(["brand", "segment", "market"]):
        assert g.weeks.sum() <= planner.MAX_PER_YEAR
        g = g.sort_values("week_ending")
        starts = pd.to_datetime(g.week_ending)
        ends = starts + pd.to_timedelta((g.weeks - 1) * 7, unit="D")
        gaps = (starts.iloc[1:].values - ends.iloc[:-1].values) / np.timedelta64(7, "D")
        assert (gaps > planner.MIN_GAP).all()


def test_plan_beats_this_year(plan):
    s = plan["summary"]
    assert s["joint_value"] > s["this_year"]["joint_value"]
    assert s["our_margin"] > s["this_year"]["our_net"]


def test_plan_endpoint():
    from fastapi.testclient import TestClient
    from api.main import app
    c = TestClient(app)
    r = c.get("/api/plan?year=2027").json()
    assert r["year"] == 2027 and "levers" in r and "this_year" in r["summary"]
    assert c.get("/api/plan?year=2040").status_code == 400


def test_pages_that_ask_at_once_share_one_calculation(monkeypatch):
    """A cold start used to run the same model once per waiting page, long enough for the web app to give up."""
    from concurrent.futures import ThreadPoolExecutor

    from growthlens import analytics
    runs, real = [], analytics.add_switching
    monkeypatch.setattr(analytics, "add_switching", lambda ev, seg: runs.append(seg) or real(ev, seg))
    monkeypatch.setattr(analytics, "_PORTFOLIO_CACHE", {})
    analytics._all_events()
    once = len(runs)
    analytics._PORTFOLIO_CACHE.clear()
    runs.clear()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: analytics._all_events(), range(4)))
    assert len(runs) == once
