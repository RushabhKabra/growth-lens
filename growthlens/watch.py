"""Is everything that should have happened, happened?

    python -m growthlens.watch        prints what is wrong and exits with 1, or prints "All well"

Run it from a schedule (ops/crontab.example): Monday at 08:00, an hour after the report is due, and each morning for the
backup. With GL_ALERT_WEBHOOK set (Slack, Teams or anything that takes {"text": ...}) it also posts there. The message
never holds sales figures, file names or retailers. It can't tell you the whole computer is off: for that, have an
outside monitor call /api/ready.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta

from . import config, db, loads, shared, state

REPORT_DUE_HOUR = 8         # Mondays
BACKUP_HOURS = 36
MODEL_DAYS = 8


def _latest_report() -> dict:
    p = config.REPORT_DIR / "latest.json"
    return json.loads(p.read_text()) if p.exists() else {}


def report_late(now: datetime) -> str | None:
    """The Monday whose report is missing, if any."""
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    if now < monday + timedelta(hours=REPORT_DUE_HOUR):
        monday -= timedelta(days=7)
    made = _latest_report().get("generated_at")
    return None if made and datetime.fromisoformat(made) >= monday else str(monday.date())


def ready(now: datetime | None = None) -> dict:
    """For a monitor: can the app answer, and how old is what it shows?"""
    now = now or datetime.now()
    if not config.DB_PATH.exists():
        return {"ready": False, "reason": "no model yet"}
    try:
        loads.current()                                    # notices a load that died without a word
        load = state.get("last_load")
    except shared.Unavailable as e:
        return {"ready": False, "reason": str(e)}
    except sqlite3.Error as e:
        return {"ready": False, "reason": f"state.db can't be read: {e}"}
    live = db.model()                                      # where this server reads it
    built = datetime.fromtimestamp(live.stat().st_mtime)
    return {"ready": True, "snapshot": live.stem, "built_at": built.isoformat(timespec="seconds"),
            "age_hours": round((now - built).total_seconds() / 3600, 1),
            "last_load": {k: load.get(k) for k in ("at", "result", "seconds")} if load else None,
            "report_late": report_late(now) is not None}


def problems(now: datetime | None = None) -> list[str]:
    now = now or datetime.now()
    r = ready(now)
    if not r["ready"]:
        return [f"The app can't show anything: {r['reason']}"]
    out = []
    if monday := report_late(now):
        out.append(f"The report for Monday {monday} hasn't been built")
    if (load := r["last_load"]) and load["result"] != "published":
        out.append(f"The last load ({load['at'].replace('T', ' ')}) was {load['result']}, so the numbers are the ones from before")
    if r["age_hours"] > 24 * MODEL_DAYS:
        out.append(f"The numbers are {r['age_hours'] / 24:.0f} days old")
    if os.getenv("GL_BACKUP_DIR"):
        b = state.get("last_backup")
        if not b or now - datetime.fromisoformat(b["at"]) > timedelta(hours=BACKUP_HOURS):
            out.append(f"No backup since {b['at'].replace('T', ' ')}" if b else "There has never been a backup")
        elif b.get("problem"):
            out.append("The last backup didn't pass its restore test")
    return out


def main() -> None:
    found = problems()
    if not found:
        print("All well")
        return
    text = "Growth Lens needs attention. " + ". ".join(found) + "."
    print(text)
    if url := os.getenv("GL_ALERT_WEBHOOK"):
        import httpx
        try:
            httpx.post(url, json={"text": text}, timeout=15).raise_for_status()
        except httpx.HTTPError as e:
            print(f"The alert could not be sent: {type(e).__name__}")       # not the address, which is a secret
            raise SystemExit(2) from None
    raise SystemExit(1)


if __name__ == "__main__":
    main()
