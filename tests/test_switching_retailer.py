"""Cannibalization of our own items, switching from competitors, and the retailer's P&L."""
import json

import pytest

from growthlens import config, metrics


def test_promo_roi_nets_out_own_switching():
    base = metrics.promo_roi(150, 20, 250, 0.50, 0.90, 50, 0.25)
    net = metrics.promo_roi(150, 20, 250, 0.50, 0.90, 50, 0.25, own_switch_rate=0.20)
    # margin = (150 x 0.8 - 20) x 0.90 = 90 instead of (150 - 20) x 0.90 = 117
    assert net["incremental_margin"] == pytest.approx(90.0)
    assert base["incremental_margin"] == pytest.approx(117.0)
    # break-even lift rises: (0.25*0.5*100 + 50 + 0.9*20) / (100 * (0.8*0.9 - 0.125)) = 80.5 / 59.5
    assert net["breakeven_lift"] == pytest.approx(80.5 / 59.5)
    assert net["breakeven_funded_pct"] == pytest.approx((90 - 50) / (0.5 * 250))


def test_retailer_gain_by_hand():
    # I=150, D=20, U=250, d=0.50, p=4.00, r=0.30, we fund 25%; 30 units switched from a $3.00 item
    r = metrics.retailer_gain(150, 20, 250, 0.50, 4.00, 0.30, 0.25, [(30, 3.00)])
    category = 130 * 4.00 * 0.30 - 30 * 3.00 * 0.30            # 156 - 27 = 129
    assert r["retailer_category_margin"] == pytest.approx(category)
    assert r["retailer_discount_cost"] == pytest.approx(250 * 0.75 * 0.50)
    assert r["retailer_gain"] == pytest.approx(category - 93.75)
    assert 1 - category / (250 * 0.50) < 0                      # the category gain covers the whole discount,
    assert r["retailer_breakeven_funded_pct"] == 0.0            # so they'd break even with us funding nothing


def test_switching_recovers_what_the_generator_planted():
    from growthlens import switching
    truth = json.loads((config.RAW_DIR / "_generator_truth.json").read_text())
    m = switching.summary()
    for grp in ("buns", "breakfast"):
        assert m["own_rate"][grp]["rate"] == pytest.approx(truth["own_switch_rate"], abs=0.03)
    # loaves include multigrain, where our other brand also takes the competitor hit
    assert truth["own_switch_rate"] - 0.02 < m["own_rate"]["loaves"]["rate"] < truth["own_switch_rate"] + 0.06
    assert m["competitor_loss_per_item"] == pytest.approx(truth["competitor_switch_per_item"], abs=0.02)


def test_events_carry_net_lift_and_both_sides():
    from growthlens import analytics
    ev = analytics.promotions("Maple Hearth", "Hamburger Buns", "Northway Grocers - Ontario")["events"]
    e = ev[0]
    assert e["net_incremental"] == pytest.approx(e["incremental"] * (1 - e["own_switch_rate"]))
    assert e["category_incremental"] < e["net_incremental"] < e["incremental"]
    assert {"retailer_gain", "retailer_breakeven_funded_pct", "win_win", "fair_funded_pct"} <= e.keys()
    for x in ev:
        assert x["win_win"] == (x["retailer_breakeven_funded_pct"] <= x["breakeven_funded_pct"])
