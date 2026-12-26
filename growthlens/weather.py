"""Weekly weather per region, from Open-Meteo (free, no API key, CC BY 4.0).

    make weather        fetches daily history since 2014 for one city per region (two for
                        the West) and writes data/reference/weather_daily.csv
    forecast()          next 16 days, fetched live when the app asks (cached for an hour)

Weekly figures run Sunday to Saturday, like the sales weeks: mean temperature, rain and
snow in mm, and the temperature against normal for that week of the year (the 2014-2023
average for the same ISO week). [Assumption] one or two cities stand in for a whole region.

When the history file hasn't been fetched (no internet, or a host that blocks the API),
weekly_history() returns a synthetic stand-in built from typical seasonal curves plus
random swings, clearly labelled as such, so the app and the tests still run.

Weather data by Open-Meteo.com, CC BY 4.0. https://open-meteo.com/
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

import numpy as np
import pandas as pd

from . import config

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HISTORY_FILE = config.ROOT / "data" / "reference" / "weather_daily.csv"
NORMAL_YEARS = (2014, 2023)
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"

# region -> [(city, lat, lon, weight)]. [Assumption] the cities and weights.
CITIES = {
    "Ontario": [("Toronto", 43.65, -79.38, 1.0)],
    "Quebec": [("Montréal", 45.50, -73.57, 1.0)],
    "West": [("Calgary", 51.05, -114.07, 0.5), ("Vancouver", 49.28, -123.12, 0.5)],
    "Atlantic": [("Halifax", 44.65, -63.57, 1.0)],
}
# synthetic stand-in: (annual mean °C, half the summer-winter swing °C), by region
_CLIMATE = {"Ontario": (8.5, 14.0), "Quebec": (6.5, 16.0), "West": (7.0, 10.5), "Atlantic": (7.0, 11.0)}


RETRY_WAITS = (10, 30, 90)          # seconds before the 2nd, 3rd and 4th try


def _get(url: str, params: dict, timeout: float = 30.0, waits: tuple = RETRY_WAITS) -> dict:
    """GET JSON, trying again after network errors, timeouts, 429 and 5xx (a free API on shared
    runners has bad minutes). Other HTTP errors, such as 400, fail at once."""
    q = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(len(waits) + 1):
        try:
            with urllib.request.urlopen(q, timeout=timeout) as r:  # noqa: S310 (fixed https hosts)
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500 or attempt == len(waits):
                raise
            reason = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == len(waits):
                raise
            reason = str(getattr(e, "reason", e))
        print(f"open-meteo: {reason}; trying again in {waits[attempt]} s")
        time.sleep(waits[attempt])
    raise RuntimeError("unreachable")


def fetch_history(start: str = "2014-01-01", end: str | None = None) -> pd.DataFrame:
    """Daily mean temperature and precipitation for every city, from the Open-Meteo archive."""
    end = end or date.today().isoformat()
    frames = []
    for region, cities in CITIES.items():
        for city, lat, lon, w in cities:
            js = _get(ARCHIVE_URL, {"latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
                                    "daily": "temperature_2m_mean,precipitation_sum",
                                    "timezone": "America/Toronto"}, timeout=120)
            d = js["daily"]
            frames.append(pd.DataFrame({"region": region, "city": city, "weight": w, "date": d["time"],
                                        "temp_c": d["temperature_2m_mean"], "precip_mm": d["precipitation_sum"]}))
            time.sleep(1)                                           # be polite to a free API
    df = pd.concat(frames, ignore_index=True)
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(HISTORY_FILE, index=False)
    return df


def _weekly(daily: pd.DataFrame) -> pd.DataFrame:
    d = daily.copy()
    d["date"] = pd.to_datetime(d.date)
    d = (d.assign(t=d.temp_c * d.weight, p=d.precip_mm * d.weight)
         .groupby(["region", "date"]).agg(temp_c=("t", "sum"), precip_mm=("p", "sum"), w=("weight", "sum")).reset_index())
    d["temp_c"] /= d.w
    d["precip_mm"] /= d.w
    d["week_ending"] = d.date + pd.to_timedelta((5 - d.date.dt.weekday) % 7, unit="D")
    wk = d.groupby(["region", "week_ending"]).agg(temp_c=("temp_c", "mean"), precip_mm=("precip_mm", "sum"),
                                                  days=("date", "size")).reset_index()
    wk = wk[wk.days == 7].drop(columns="days")
    wk["iso_week"] = wk.week_ending.dt.isocalendar().week.astype(int).clip(upper=52)
    base = wk[wk.week_ending.dt.year.between(*NORMAL_YEARS)]
    normal = base.groupby(["region", "iso_week"]).temp_c.mean()
    # smooth the normal over neighbouring weeks so one odd year doesn't set it
    normal = normal.groupby(level=0, group_keys=False).apply(
        lambda s: pd.Series(np.convolve(np.r_[s.values[-2:], s.values, s.values[:2]], np.ones(5) / 5, "valid"), index=s.index))
    wk = wk.join(normal.rename("temp_normal_c"), on=["region", "iso_week"])
    wk["temp_anomaly_c"] = wk.temp_c - wk.temp_normal_c
    return wk.drop(columns="iso_week")


def synthetic_weekly(first: str = "2014-01-04", last: str = "2035-12-29") -> pd.DataFrame:
    """Stand-in when real weather hasn't been fetched: a seasonal curve per region plus
    persistent random swings (AR(1), about ±2.5 °C). Not real weather."""
    rng = np.random.default_rng(config.SEED + 101)
    weeks = pd.date_range(first, last, freq="W-SAT")
    doy = weeks.dayofyear.values
    rows = []
    for region, (mean, amp) in _CLIMATE.items():
        normal = mean - amp * np.cos(2 * np.pi * (doy - 20) / 365.25)
        a = np.zeros(len(weeks))
        e = rng.normal(0, 1.6, len(weeks))
        for i in range(1, len(weeks)):
            a[i] = 0.55 * a[i - 1] + e[i]
        rain = rng.gamma(1.6, 11, len(weeks))
        rows.append(pd.DataFrame({"region": region, "week_ending": weeks, "temp_c": normal + a,
                                  "precip_mm": rain, "temp_normal_c": normal, "temp_anomaly_c": a}))
    return pd.concat(rows, ignore_index=True)


def weekly_history() -> tuple[pd.DataFrame, str]:
    """(weekly weather by region, source label). Real Open-Meteo data when fetched, else the stand-in."""
    if HISTORY_FILE.exists():
        return _weekly(pd.read_csv(HISTORY_FILE)), f"Open-Meteo history, {ATTRIBUTION}"
    return synthetic_weekly(), "SYNTHETIC stand-in (run `make weather` to fetch real Open-Meteo history)"


_FORECAST_CACHE: dict = {}


def forecast(timeout: float = 4.0) -> dict:
    """Next 16 days per region, live from Open-Meteo, cached for an hour. Never raises:
    returns {"available": False, "reason": ...} when the API can't be reached."""
    hit = _FORECAST_CACHE.get("f")
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    try:
        frames = []
        for region, cities in CITIES.items():
            for city, lat, lon, w in cities:
                js = _get(FORECAST_URL, {"latitude": lat, "longitude": lon, "forecast_days": 16,
                                         "daily": "temperature_2m_mean,precipitation_sum",
                                         "timezone": "America/Toronto"}, timeout=timeout, waits=(1,))     # a person is waiting
                d = js["daily"]
                frames.append(pd.DataFrame({"region": region, "city": city, "weight": w, "date": d["time"],
                                            "temp_c": d["temperature_2m_mean"], "precip_mm": d["precipitation_sum"]}))
        daily = pd.concat(frames, ignore_index=True)
        out = {"available": True, "source": f"Open-Meteo forecast, {ATTRIBUTION}", "daily": daily}
    except Exception as e:                                          # network blocked, timeout, API change
        out = {"available": False, "reason": f"Open-Meteo forecast not reachable from this server ({type(e).__name__})."}
    _FORECAST_CACHE["f"] = (time.time(), out)
    return out


if __name__ == "__main__":
    df = fetch_history()
    print(f"wrote {len(df):,} daily rows to {HISTORY_FILE}")
