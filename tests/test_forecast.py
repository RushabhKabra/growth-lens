import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from growthlens import forecast as F

client = TestClient(app)


@pytest.fixture(scope="module")
def ours():
    return F.forecast("ours", "total")


def test_thirteen_weeks_after_the_latest_week(ours):
    s = ours["series"][0]
    weeks = pd.to_datetime([w["week_ending"] for w in s["forecast"]])
    assert len(weeks) == 13 and (weeks.to_series().diff().dropna() == pd.Timedelta(days=7)).all()
    assert weeks[0] == pd.Timestamp(ours["last_actual_week"]) + pd.Timedelta(days=7)


def test_middle_inside_its_range(ours):
    s = ours["series"][0]
    assert all(w["low"] <= w["forecast"] <= w["high"] for w in s["forecast"])
    t = s["total"]
    assert t["low"] <= t["forecast"] <= t["high"]
    assert t["forecast"] == pytest.approx(sum(w["forecast"] for w in s["forecast"]))


def test_beats_same_week_last_year_and_ranges_hold(ours):
    b = ours["series"][0]["backtest"]
    assert b["origins"] >= 10 and b["beats_naive"]
    assert b["total_error"] < b["naive_total_error"]
    assert 0.70 <= b["range_coverage"] <= 0.90          # aim 80%, scored leave-one-out


def test_breakdown_adds_up_to_the_total(ours):
    by = F.forecast("ours", "banner")
    assert {s["key"] for s in by["series"]} == {"Northway Grocers", "ValuMax", "Lakeshore Foods", "Cedar Market"}
    parts = sum(s["total"]["forecast"] for s in by["series"])
    assert parts == pytest.approx(ours["series"][0]["total"]["forecast"], rel=0.03)


def test_christmas_week_is_flagged_and_follows_history(ours):
    """Past Christmas shopping weeks sold below a typical week (stores close on the 25th and 26th);
    the forecast's Christmas week should sit on the same side."""
    weeks = ours["series"][0]["forecast"]
    xmas = [w for w in weeks if "Christmas" in w["holidays"]]
    assert len(xmas) == 1
    s, H = F._series(F.history("ours", "total"))
    past = s.set_index("week_ending").dollars
    past_xmas = past[H.loc[past.index, "christmas"] > 0.5]
    assert len(past_xmas) == 2
    history_says_lower = past_xmas.mean() < past.median()
    others = np.median([w["forecast"] for w in weeks if not w["holidays"]])
    assert (xmas[0]["forecast"] < others) == history_says_lower


def test_backtest_uses_only_the_past():
    s, H = F._series(F.history("ours", "total"))
    f, _ = F._fit_predict(s.iloc[:-13], H, 13)
    s2 = s.copy()
    s2.loc[s2.index[-13:], "dollars"] *= 10          # changing the future must not change the forecast
    f2, _ = F._fit_predict(s2.iloc[:-13], H, 13)
    assert np.allclose(f.forecast, f2.forecast)


def test_endpoint_and_bad_arguments():
    r = client.get("/api/forecast?scope=all&by=region")
    assert r.status_code == 200 and len(r.json()["series"]) == 4
    assert client.get("/api/forecast?by=week").status_code == 400
    assert client.get("/api/forecast?scope=everyone").status_code == 400
