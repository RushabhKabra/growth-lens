"""Append-only audit log of actions that change data or produce outputs
(Council 3, engineer: "nothing records who loaded which file").

One JSON object per line in data/audit.jsonl. Results are never logged, only the action.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime

from . import config

PATH = config.DATA_DIR / "audit.jsonl"
_LOCK = threading.Lock()


def log(action: str, actor: str, **detail) -> None:
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "action": action, "actor": actor, **detail}
    with _LOCK:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        with PATH.open("a") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")


def recent(limit: int = 50) -> list[dict]:
    if not PATH.exists():
        return []
    lines = PATH.read_text().splitlines()[-limit:]
    return [json.loads(l) for l in reversed(lines)]
