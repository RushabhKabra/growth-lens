"""Feed freshness: for each source, what arrived, which weeks it covers, and whether
the next delivery is late (Council 3, senior analyst).

The expected lags are assumptions about vendor schedules, set in config.FEED_SCHEDULE.
"as of" is today unless GL_AS_OF is set (tests and demos pin it).
"""
from __future__ import annotations

import os
from datetime import date, timedelta

import pandas as pd

from . import config


def as_of() -> date:
    return date.fromisoformat(os.environ["GL_AS_OF"]) if os.getenv("GL_AS_OF") else date.today()


def status(load_log: pd.DataFrame) -> list[dict]:
    today = as_of()
    out = []
    for source, sched in config.FEED_SCHEDULE.items():
        rows = load_log[load_log.source_type == source]
        if rows.empty:
            out.append({"source": source, "label": sched["label"], "status": "missing", "files": 0})
            continue
        last_week = pd.to_datetime(rows.last_week.dropna()).max()
        arrived = pd.to_datetime(rows.arrived_at).max()
        period = sched["period_days"]
        # the next period ends `period` days after the last one loaded and is due `lag` days later
        next_end = (last_week + timedelta(days=period)).date()
        due = next_end + timedelta(days=sched["lag_days"])
        state = "late" if today > due else "on time"
        out.append({
            "source": source, "label": sched["label"], "files": int(len(rows)),
            "last_week_loaded": str(last_week.date()), "last_arrival": str(arrived.date()),
            "next_period_ends": str(next_end), "next_due": str(due), "status": state,
            "days_late": max(0, (today - due).days), "expected_lag_days": sched["lag_days"],
        })
    return out
