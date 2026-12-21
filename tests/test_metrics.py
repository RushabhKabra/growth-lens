"""Each metric against a hand-calculated fixture. The same numbers appear in METRICS.md."""
import math

import numpy as np
import pandas as pd
import pytest

from growthlens import metrics as m


def test_share():
    assert m.share(250, 1000) == 0.25
    assert m.share_change_pts(0.25, 0.27) == pytest.approx(-2.0)
    assert math.isnan(m.share(5, 0))


def test_yoy_and_contribution():
    assert m.yoy(105, 100) == pytest.approx(0.05)
    assert m.contribution(-30, 1000) == pytest.approx(-0.03)


def test_acv():
    # stores A..D have ACV $10M, $6M, $4M, $5M; the item scans in A and C
    assert m.acv_pct([10, 4], [10, 6, 4, 5]) == pytest.approx(56.0)


def test_velocity():
    assert m.velocity(5600, 56) == pytest.approx(100.0)
    assert m.velocity(22400, 56, weeks=4) == pytest.approx(100.0)


UNITS = [100, 104, 96, 100, 250, 80, 102, 98, 100]
PROMO = [0, 0, 0, 0, 1, 0, 0, 0, 0]


def test_baseline_incremental_lift_dip():
    base = m.baseline(UNITS, PROMO, window=4)
    assert base[4] == 100                      # median(100, 104, 96, 100)
    inc = m.incremental(UNITS, base)
    assert inc[4] == 150
    assert m.lift(inc[4], base[4]) == pytest.approx(1.5)
    assert base[5] == 100                       # week after promo is not a clean week
    assert m.post_promo_dip(UNITS[5], base[5]) == pytest.approx(-0.20)
    assert base[0] == 100                       # no history yet: median of first clean weeks
    # the post-promo week (index 5) is excluded from later baselines
    assert base[8] == np.median([96, 100, 102, 98])


def test_promo_roi():
    r = m.promo_roi(incremental_units=150, dip_units=20, promo_units=250,
                    discount_per_unit=1.00, unit_margin=0.90, fixed_fee=100)
    assert r["spend"] == pytest.approx(350)
    assert r["incremental_margin"] == pytest.approx(117)
    assert r["roi"] == pytest.approx((117 - 350) / 350)
    # our share of the discount (1.00) exceeds the unit margin (0.90): no lift can break even
    assert r["breakeven_lift"] == float("inf")
    assert r["breakeven_funded_pct"] == pytest.approx((117 - 100) / 250)   # 6.8%


def test_promo_roi_funding_flips_the_answer():
    # METRICS.md example 2: $0.50 off, $0.90 margin, $50 fee, 100 baseline + 150 incremental units
    full = m.promo_roi(150, 20, 250, 0.50, 0.90, 50, funded_pct=1.0)
    quarter = m.promo_roi(150, 20, 250, 0.50, 0.90, 50, funded_pct=0.25)
    assert full["roi"] == pytest.approx((117 - 175) / 175)       # -33%
    assert quarter["roi"] == pytest.approx((117 - 81.25) / 81.25)  # +44%
    assert full["breakeven_lift"] == pytest.approx(2.95)          # (50 + 50 + 18) / (100 x 0.40)
    assert full["breakeven_funded_pct"] == pytest.approx(0.536)   # (117 - 50) / (0.50 x 250)


def test_breakeven_lift_gives_zero_roi():
    be = m.promo_roi(150, 20, 250, 0.50, 0.90, 50)["breakeven_lift"]
    inc = be * 100
    assert m.promo_roi(inc, 20, 100 + inc, 0.50, 0.90, 50)["roi"] == pytest.approx(0, abs=1e-9)


def test_baseline_skips_competitor_promo_and_multiweek_dip():
    units = [100, 100, 100, 100, 300, 70, 80, 100, 100, 160, 100, 100]
    promo = [0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0]
    comp = [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0]      # competitor deal in week 9 pulls nothing in; 160 is noise
    base = m.baseline(units, promo, window=4, post_weeks=2, exclude=comp)
    assert m.post_promo_mask(promo, 2).tolist()[5:7] == [True, True]
    assert base[11] == 100                       # weeks 5, 6 (dip) and 9 (competitor) are not clean
    dip = m.post_promo_dip(70 + 80, base[5] + base[6])
    assert dip == pytest.approx(-0.25)           # the two-week dip is fully counted


def test_baseline_treats_missing_weeks_as_missing():
    units = [100, 100, 100, 100, 300, float("nan"), 60, 100]
    promo = [0, 0, 0, 0, 1, 0, 0, 0]
    base = m.baseline(units, promo, window=4, post_weeks=1)
    # the calendar week after the promo is missing; week 6 is not treated as "the week after"
    assert m.post_promo_mask(promo, 1).tolist() == [False] * 5 + [True, False, False]
    assert base[7] == 100                        # the gap and the promo stay out of the baseline


def test_elasticity_recovers_known_value():
    rng = np.random.default_rng(1)
    rows = []
    for s in range(6):
        base = np.where(np.arange(104) >= 50 + s, 3.99, 3.49) * (1 + 0.05 * s)
        disc = np.where(rng.random(104) < 0.15, rng.choice([0.2, 0.3], 104), 0.0)
        price = base * (1 - disc)
        units = 1000 * base ** -1.5 * (price / base) ** -3.0 * np.exp(rng.normal(0, 0.02, 104))
        rows.append(pd.DataFrame({"units": units, "price": price, "base_price": base, "on_promo": disc > 0,
                                  "week_of_year": np.arange(104) % 52 + 1, "t": np.arange(104), "series": f"s{s}"}))
    est = m.log_log_elasticity(pd.concat(rows))
    assert est["elasticity"] == pytest.approx(-1.5, abs=0.05)
    assert est["ci_low"] < -1.5 < est["ci_high"]
    assert est["promo_elasticity"] == pytest.approx(-3.0, abs=0.1)


def test_lift_interval():
    lo, hi = m.lift_interval(units=250, baseline_units=100, sigma=0.10, weeks=1)
    assert lo == pytest.approx(250 / (100 * np.exp(0.196)) - 1)
    assert hi == pytest.approx(250 / (100 * np.exp(-0.196)) - 1)
    lo2, hi2 = m.lift_interval(250, 100, 0.10, weeks=4)          # more weeks, narrower range
    assert hi2 - lo2 < hi - lo
    # baseline error doesn't average away: same as before for one week, wider for four
    assert m.lift_interval(250, 100, 0.10, 1, baseline_weeks=8) == pytest.approx((lo, hi))
    lo3, hi3 = m.lift_interval(250, 100, 0.10, 4, baseline_weeks=8)
    assert hi2 - lo2 < hi3 - lo3 < hi - lo


def test_range_of_sum_adds_in_quadrature():
    lo, hi = m.range_of_sum([10, 20], [10 - 1.96 * 3, 20 - 1.96 * 4], [10 + 1.96 * 3, 20 + 1.96 * 4])
    assert (lo, hi) == pytest.approx((30 - 1.96 * 5, 30 + 1.96 * 5))
