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
