"""Holiday and retail-event calendar for every region, any year (2024-2035 by default).

Statutory holidays come from the `holidays` package (Government of Canada and provincial
rules, maintained upstream), so 2027 and later years need no hand-typed dates. Retail
events with no day off (Mother's Day, Father's Day, Halloween, the big game) are computed.

Each holiday is assigned to the retail week (Sunday to Saturday, ending Saturday) in which
people shop for it: the Saturday before a Monday long weekend or a Sunday event, otherwise
the week holding the day before. [Assumption] that shopping happens before, not on, the day.

Each holiday also carries a "prior": the effect of its US counterpart on weekly food sales,
measured on the M5 Walmart data (research/m5_calibration.py). The app replaces the prior
with the effect fitted on our own sales wherever there is enough history.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

# region in our data -> province whose statutory calendar stands in for it. [Assumption]
REGION_SUBDIV = {"Ontario": "ON", "Quebec": "QC", "West": "AB", "Atlantic": "NS"}

# holiday name (as the holidays package spells it) -> group. None = no measurable retail effect.
NAME_GROUP = {
    "New Year's Day": "new_year",
    "Family Day": "winter_long_weekend",
    "Good Friday": "easter",
    "Easter Monday": None,
    "Victoria Day": "spring_long_weekend",
    "National Patriots' Day": "spring_long_weekend",
    "Saint Jean Baptiste Day": "national_day",
    "Canada Day": "national_day",
    "Civic Holiday": "civic_holiday",
    "Natal Day": "civic_holiday",
    "Labour Day": "labour_day",
    "Thanksgiving Day": "thanksgiving",
    "Remembrance Day": None,
    "National Day for Truth and Reconciliation": None,
    "Christmas Day": "christmas",
    "Boxing Day": None,
}
# group -> M5 group whose effect is the prior (civic holiday borrows Labour Day). [Assumption]
PRIOR_FROM = {"civic_holiday": "labour_day"}
GROUP_LABEL = {
    "new_year": "New Year", "winter_long_weekend": "Family Day / Heritage Day long weekend",
    "easter": "Easter", "mothers_day": "Mother's Day", "spring_long_weekend": "Victoria Day long weekend",
    "fathers_day": "Father's Day", "national_day": "Canada Day / Fête nationale",
    "civic_holiday": "Civic Holiday long weekend", "labour_day": "Labour Day long weekend",
    "thanksgiving": "Thanksgiving", "halloween": "Halloween", "christmas": "Christmas", "big_game": "Super Bowl weekend",
}
SUMMER_LONG_WEEKENDS = {"spring_long_weekend", "national_day", "civic_holiday", "labour_day"}
PRIORS_PATH = Path(__file__).with_name("priors") / "m5_priors.json"


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def retail_events(year: int) -> list[tuple[date, str, str]]:
    """Shopping events with no statutory day off, the same in every region."""
    big_game = _nth_weekday(year, 2, 6, 2 if year >= 2022 else 1)    # 2nd Sunday in Feb since 2022
    return [
        (big_game, "Super Bowl Sunday", "big_game"),
        (_nth_weekday(year, 5, 6, 2), "Mother's Day", "mothers_day"),
        (_nth_weekday(year, 6, 6, 3), "Father's Day", "fathers_day"),
        (date(year, 10, 31), "Halloween", "halloween"),
    ]


def shopping_week(d: date) -> date:
    """Saturday that ends the Sunday-Saturday week in which people shop for day d.

    Sunday to Wednesday: the week before (a Monday long weekend, or Christmas on a
    Tuesday, is shopped for the Saturday before). Thursday to Saturday: that week.
    """
    days_after_saturday = (d.weekday() - 5) % 7     # Sat 0, Sun 1 ... Fri 6
    if days_after_saturday <= 4:                    # Sat..Wed
        return d - timedelta(days=days_after_saturday)
    return d + timedelta(days=7 - days_after_saturday)


@lru_cache(maxsize=1)
def priors() -> dict:
    if PRIORS_PATH.exists():
        return json.loads(PRIORS_PATH.read_text())
    return {"holiday_multipliers": {}}


def prior_for(group: str) -> dict:
    m = priors().get("holiday_multipliers", {}).get(PRIOR_FROM.get(group, group))
    return m or {"multiplier": 1.0, "low": 1.0, "high": 1.0, "n_weeks": 0}


def holidays_table(first_year: int = 2024, last_year: int = 2035) -> pd.DataFrame:
    """One row per region x holiday: date, name, group, shopping week and the M5 prior."""
    return _holidays_table(first_year, last_year).copy()


@lru_cache(maxsize=4)
def _holidays_table(first_year: int, last_year: int) -> pd.DataFrame:
    import holidays as hol
    rows = []
    years = list(range(first_year, last_year + 1))
    for region, sub in REGION_SUBDIV.items():
        h = hol.Canada(subdiv=sub, years=years, categories=("public", "optional"))
        seen = set()
        for d, name in sorted(h.items()):
            name = name.replace(" (observed)", "")
            group = NAME_GROUP.get(name)
            if group is None or (name, d.year) in seen:
                continue
            seen.add((name, d.year))
            rows.append((region, d, name, group, "statutory"))
        for y in years:
            for d, name, group in retail_events(y):
                rows.append((region, d, name, group, "retail event"))
            if ("Thanksgiving Day", y) not in seen:              # observed everywhere, statutory or not
                d = _nth_weekday(y, 10, 0, 2)
                rows.append((region, d, "Thanksgiving Day", "thanksgiving", "retail event"))
    df = pd.DataFrame(rows, columns=["region", "holiday_date", "holiday", "holiday_group", "kind"])
    df["week_ending"] = df.holiday_date.map(shopping_week)
    df["label"] = df.holiday_group.map(GROUP_LABEL)
    p = df.holiday_group.map(prior_for)
    df["prior_multiplier"] = p.map(lambda x: x["multiplier"])
    df["prior_low"] = p.map(lambda x: x["low"])
    df["prior_high"] = p.map(lambda x: x["high"])
    df["summer_long_weekend"] = df.holiday_group.isin(SUMMER_LONG_WEEKENDS)
    df["holiday_date"] = pd.to_datetime(df.holiday_date)
    df["week_ending"] = pd.to_datetime(df.week_ending)
    return df.sort_values(["region", "holiday_date"]).reset_index(drop=True)


def week_groups(region: str, week_endings) -> pd.DataFrame:
    """0/1 matrix: rows = the given week endings, columns = holiday groups, for one region."""
    t = holidays_table()
    t = t[t.region == region]
    w = pd.to_datetime(pd.Series(week_endings))
    cols = sorted(GROUP_LABEL)
    out = np.zeros((len(w), len(cols)), dtype=int)
    pos, col = {d: i for i, d in enumerate(w)}, {g: j for j, g in enumerate(cols)}
    for week, group in zip(t.week_ending, t.holiday_group):
        if week in pos:
            out[pos[week], col[group]] = 1
    return pd.DataFrame(out, columns=cols)
