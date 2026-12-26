"""Issue register: the discrepancy log's memory across pipeline runs.

The DuckDB model is rebuilt from scratch on every run, so the register lives outside
it, in data/state.db. Each issue gets a stable key (check, source, entity,
week). On every run an issue is:

- new          first seen in this run
- recurring    seen in an earlier run and still present
- acknowledged someone took ownership (owner + note); stays acknowledged while present
- resolved     was in the register but is gone in this run (resolved_at is set)

Council 3 (senior analyst): "the same 10 issues come back every run".
"""
from __future__ import annotations

import hashlib

import pandas as pd

from . import state


def issue_key(check: str, source: str, entity: str, week) -> str:
    week = "" if week is None or pd.isna(week) else str(pd.Timestamp(week).date())
    raw = "|".join([check, source, str(entity), week])
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def load() -> dict:
    return state.get("issues")


STATUS = ["status", "first_seen", "owner", "note", "acknowledged_at"]


def _update(reg: dict, issues: pd.DataFrame, run_id: str) -> pd.DataFrame:
    now = state.now()
    issues = issues.drop(columns=[c for c in (*STATUS, "issue_key") if c in issues])
    issues["issue_key"] = [issue_key(r.check_name, r.source, r.entity, r.week_ending) for r in issues.itertuples()]
    present = set(issues.issue_key)
    for r in issues.itertuples():
        e = reg.get(r.issue_key)
        if e is None or e.get("status") == "resolved":
            reg[r.issue_key] = {"check_name": r.check_name, "source": r.source, "entity": str(r.entity),
                                "week_ending": None if pd.isna(r.week_ending) else str(pd.Timestamp(r.week_ending).date()),
                                "first_seen": now, "first_run": run_id, "status": "new",
                                "owner": None, "note": None, "acknowledged_at": None,
                                "reopened": e is not None}
        else:
            if e["status"] != "acknowledged":
                e["status"] = "recurring" if e["first_run"] != run_id else "new"
            e.pop("resolved_at", None)
        reg[r.issue_key]["last_seen"] = now
        reg[r.issue_key]["last_run"] = run_id
    for k, e in reg.items():
        if k not in present and e.get("status") != "resolved":
            e["status"] = "resolved"
            e["resolved_at"] = now
    return with_status(issues, reg)


def with_status(issues: pd.DataFrame, reg: dict | None = None) -> pd.DataFrame:
    """The same issues with each one's status and owner as they are now."""
    reg = load() if reg is None else reg
    issues = issues.copy()
    for c in STATUS:
        issues[c] = [reg.get(k, {}).get(c) for k in issues.issue_key]
    return issues


def preview(issues: pd.DataFrame, run_id: str) -> pd.DataFrame:
    """This run's issues with status columns, for a model that isn't live yet. Changes nothing."""
    return _update(load(), issues, run_id)


def sync(issues: pd.DataFrame, run_id: str) -> pd.DataFrame:
    """The model with these issues is now live: update the register."""
    with state.edit("issues") as reg:
        return _update(reg, issues, run_id)


def acknowledge(key: str, owner: str, note: str = "") -> dict:
    with state.edit("issues") as reg:
        if key not in reg:
            raise KeyError(key)
        owner = owner.strip()[:80]
        if not owner:
            raise ValueError("Owner is required")
        reg[key].update(status="acknowledged", owner=owner, note=note.strip()[:300] or None, acknowledged_at=state.now())
        return {"issue_key": key, **reg[key]}


def resolved(limit: int = 20) -> list[dict]:
    rows = [{"issue_key": k, **e} for k, e in load().items() if e.get("status") == "resolved"]
    return sorted(rows, key=lambda r: r.get("resolved_at") or "", reverse=True)[:limit]


def counts() -> dict:
    out: dict[str, int] = {}
    for e in load().values():
        out[e["status"]] = out.get(e["status"], 0) + 1
    return out
