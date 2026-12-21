"""Holiday calendar, weather, and the seasonal model (season x holidays x weather)."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from growthlens import calendar, metrics, weather


def test_shopping_week_rules():
    assert calendar.shopping_week(date(2027, 5, 24)) == date(2027, 5, 22)    # Monday long weekend -> Saturday before
    assert calendar.shopping_week(date(2027, 5, 9)) == date(2027, 5, 8)      # Sunday event -> Saturday before
    assert calendar.shopping_week(date(2027, 3, 26)) == date(2027, 3, 27)    # Good Friday -> that week
    assert calendar.shopping_week(date(2027, 7, 1)) == date(2027, 7, 3)      # Thursday -> that week
    assert calendar.shopping_week(date(2028, 10, 31)) == date(2028, 10, 28)  # Tuesday Halloween -> Saturday before
    assert calendar.shopping_week(date(2030, 12, 25)) == date(2030, 12, 21)  # Wednesday Christmas -> Saturday before
    assert calendar.shopping_week(date(2027, 12, 25)) == date(2027, 12, 25)  # Saturday -> that day


def test_calendar_covers_2027_and_later_by_province():
    t = calendar.holidays_table()
    on27 = t[(t.region == "Ontario") & (t.holiday_date.dt.year == 2027)]
    assert {"Victoria Day", "Civic Holiday", "Family Day", "Canada Day"} <= set(on27.holiday)
    assert on27.set_index("holiday").loc["Victoria Day", "holiday_date"] == pd.Timestamp("2027-05-24")
    qc27 = t[(t.region == "Quebec") & (t.holiday_date.dt.year == 2027)]
    assert "Civic Holiday" not in set(qc27.holiday) and "Saint Jean Baptiste Day" in set(qc27.holiday)
    assert t.holiday_date.dt.year.max() == 2035
    assert t.prior_multiplier.between(0.7, 1.3).all()


def test_weekly_weather_anomaly_against_normal():
    d = pd.DataFrame({"region": "Ontario", "city": "Toronto", "weight": 1.0,
                      "date": pd.date_range("2014-01-01", "2026-12-31").strftime("%Y-%m-%d")})
    doy = pd.to_datetime(d.date).dt.dayofyear
    d["temp_c"] = 8 - 14 * np.cos(2 * np.pi * (doy - 20) / 365.25)
    d["precip_mm"] = 1.0
    w = weather._weekly(d)
    assert (w.week_ending.dt.weekday == 5).all()                      # weeks end Saturday, like sales
    assert w.temp_anomaly_c.abs().max() < 1.0                          # same every year -> ~normal
    assert w.precip_mm.eq(7.0).all()


def test_weather_falls_back_to_a_labelled_stand_in():
    df, source = weather.weekly_history()
    assert source.startswith("SYNTHETIC") or source.startswith("Open-Meteo")
    assert {"region", "week_ending", "temp_anomaly_c", "temp_normal_c"} <= set(df.columns)
    f = weather.forecast(timeout=2)
    assert "available" in f                                            # never raises, offline or not


def test_baseline_divides_out_the_index():
    idx = np.r_[np.ones(10), 1.3, np.ones(5)]
    units = 100 * idx
    on = np.zeros(16, bool)
    b = metrics.baseline(units, on, window=8, index=idx)
    assert b[10] == pytest.approx(130)                                 # a holiday week expects the holiday
    assert metrics.baseline(units, on, window=8)[10] == pytest.approx(100)


def test_seasonal_model_recovers_what_the_generator_planted():
    from growthlens import generate, seasonal
    buns = seasonal.fit("Hamburger Buns")
    assert buns["weather_per_degree"]["effect"] == pytest.approx(generate.BUNS_PER_DEGREE, abs=0.006)
    for g in ("national_day", "labour_day"):
        planted = calendar.prior_for(g)["multiplier"] * generate.BUNS_SUMMER_LONG_WEEKEND
        assert buns["holidays"][g]["multiplier"] == pytest.approx(planted, abs=0.05)
    loaf = seasonal.fit("White Loaf")
    assert abs(loaf["weather_per_degree"]["effect"]) < 0.005           # planted: no weather effect
    assert loaf["holidays"]["christmas"]["multiplier"] < 0.95


def test_seasonal_baseline_measures_summer_bun_lift_closer_to_truth():
    from growthlens import analytics
    err = {}
    for on in (False, True):
        ev = analytics._portfolio_events(104, seasonal_on=on)
        ev = ev[(ev.weeks == 1) & (ev.competitor_promo_weeks == 0) & ev.segment.str.contains("Buns")
                & pd.to_datetime(ev.start).dt.month.isin([5, 6, 7, 8, 9])]
        true = (1 - ev.depth_pct) ** -2.6 * 1.12 - 1
        err[on] = (ev.lift_pct - true).abs().median()
    assert err[True] < 0.2 and err[True] < err[False] / 2


def test_weather_fetch_retries_network_errors_then_gives_up(monkeypatch):
    import urllib.error
    from growthlens import weather
    calls = {"n": 0}

    class Ok:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"ok": 1}'

    def flaky(q, timeout):
        calls["n"] += 1
        if calls["n"] < 3:
            raise urllib.error.URLError("The handshake operation timed out")
        return Ok()

    monkeypatch.setattr(weather.time, "sleep", lambda s: None)
    monkeypatch.setattr(weather.urllib.request, "urlopen", flaky)
    assert weather._get("https://x.test", {}) == {"ok": 1} and calls["n"] == 3

    def bad_request(q, timeout):
        calls["n"] += 1
        raise urllib.error.HTTPError(q, 400, "bad", {}, None)

    calls["n"] = 0
    monkeypatch.setattr(weather.urllib.request, "urlopen", bad_request)
    with pytest.raises(urllib.error.HTTPError):
        weather._get("https://x.test", {})
    assert calls["n"] == 1                      # a 400 is not retried
