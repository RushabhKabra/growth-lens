"""make tune: settings chosen from the data, out of sample."""
import json

import pandas as pd
import pytest

from growthlens import config, seasonal, tune


def test_seasonal_fit_with_cutoff_uses_earlier_weeks_only():
    full = seasonal.fit("Hamburger Buns")
    early = seasonal.fit("Hamburger Buns", cutoff="2026-06-20")
    assert early["n_weeks"] < full["n_weeks"]
    assert early["k"] == full["k"]


def test_post_promo_weeks_matches_the_planted_one_week_dip():
    r = tune.post_promo_weeks(tune._our_series())
    assert r["chosen"] == 1                                   # generator: one week at 0.82
    assert r["tests"][1]["mean_shortfall"] == pytest.approx(-0.18, abs=0.04)


def test_tuned_settings_are_read_and_no_worse_on_truth():
    t = json.loads(config.TUNED_PATH.read_text())
    for k in ("baseline_window_weeks", "post_promo_weeks", "baseline_trend"):
        assert config.ASSUMPTIONS[k] == t["chosen"][k]
    assert config.SEASONAL["fourier_k"] == t["chosen"]["fourier_k"]
    assert t["chosen_score"]["wape"] <= t["default_score"]["wape"] + 0.001   # a tie goes to the simpler one
    chk = t["demo_truth_check"]
    assert chk["chosen"]["lift_error_median_abs"] <= chk["default"]["lift_error_median_abs"] + 0.005
    assert pd.Timestamp(t["holdout"]["from"]) < pd.Timestamp(config.LAST_WEEK)


def test_shared_baseline_bias_is_measured_on_held_out_weeks():
    b = json.loads(config.TUNED_PATH.read_text())["baseline_bias"]
    assert b["weeks"] == json.loads(config.TUNED_PATH.read_text())["holdout"]["weeks"]
    assert b["band"] == pytest.approx(abs(b["mean"]) + 1.96 * b["se"])
    assert config.BASELINE_BIAS["band"] == pytest.approx(b["band"])
