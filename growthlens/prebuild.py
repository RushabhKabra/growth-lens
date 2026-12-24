"""Work out the slow promotion models once, ahead of time, and save them next to the data.

    python -m growthlens.prebuild

For small servers (docs/FREE_HOSTING.md): the promotion model takes about 8 seconds of computing, which is over a
minute on a tenth of a processor, longer than a page may take. A build runs this after the pipeline; the API loads the
result when it starts. The file is used only if the data, the code and the settings are exactly the ones it was made
with, so it can't show old numbers. Local use doesn't need it.
"""
from __future__ import annotations

import hashlib
import pickle

from . import analytics, config, planner, seasonal, switching

PATH = config.DATA_DIR / "prebuilt_models.pkl"        # written by us and never uploaded, so safe to unpickle


def _fingerprint() -> str:
    h = hashlib.sha256(config.DB_PATH.read_bytes())
    files = [p for d in ("growthlens", "sql", "config") for p in (config.ROOT / d).rglob("*")
             if p.suffix in (".py", ".sql", ".json", ".csv")]
    for p in sorted({*files, config.TUNED_PATH}):
        if p.exists():
            h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


def _swap(caches: dict, old: float, new: float) -> dict:
    """Each cache key holds the database's file time, which a deploy may change. The content is checked instead."""
    def key(k):
        return new if k == old else tuple(new if x == old else x for x in k) if isinstance(k, tuple) else k
    return {name: {key(k): v for k, v in c.items()} for name, c in caches.items()}


def _caches() -> dict:
    return {"switching": switching._CACHE, "events": analytics._PORTFOLIO_CACHE, "seasonal": seasonal._CACHE,
            "plan": planner._CACHE}


def save() -> None:
    planner.plan()
    mtime = config.DB_PATH.stat().st_mtime
    tmp = PATH.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps({"fingerprint": _fingerprint(), "mtime": mtime, "caches": _caches()}))
    tmp.replace(PATH)


def load() -> bool:
    """True when the saved models match this data and code and are now in use."""
    if not PATH.exists() or not config.DB_PATH.exists():
        return False
    try:
        d = pickle.loads(PATH.read_bytes())
        if d["fingerprint"] != _fingerprint():
            return False
        ready = _swap(d["caches"], d["mtime"], config.DB_PATH.stat().st_mtime)
    except Exception:                         # another library version, or a half-written file: work it out again
        return False
    for name, cache in _caches().items():
        cache.update(ready[name])
    return True


if __name__ == "__main__":
    save()
    from . import report                      # noqa: F401  matplotlib lists the fonts once, which is slow on a small server
    print(f"Saved {config.rel(PATH)} ({PATH.stat().st_size / 1e6:.1f} MB)")
