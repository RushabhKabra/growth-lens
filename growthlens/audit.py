"""Append-only audit log of actions that change data or produce outputs
(Council 3, engineer: "nothing records who loaded which file").

One entry per action, in data/state.db. Results are never logged, only the action.
"""
from __future__ import annotations

from . import state


def log(action: str, actor: str, **detail) -> None:
    state.log({"at": state.now(), "action": action, "actor": actor, **detail})


def recent(limit: int = 50) -> list[dict]:
    return state.recent(limit)
