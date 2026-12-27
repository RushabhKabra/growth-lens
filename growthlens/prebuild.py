"""Work out the slow promotion models, and what each page of the demo asks for first, and save them next to the data.

    python -m growthlens.prebuild

For small servers (docs/FREE_HOSTING.md): the promotion model takes about 8 seconds of computing, which is over a
minute on a tenth of a processor, longer than a page may take. A build runs this after the pipeline; the API loads the
result when it starts. The file is used only if the data, the code and the settings are exactly the ones it was made
with, so it can't show old numbers. Local use doesn't need it.
"""
from __future__ import annotations

import hashlib
import os
import pickle
import subprocess
import sys
from pathlib import Path

from . import analytics, company, config, db, planner, seasonal, switching

ANSWERS = config.DATA_DIR / "prebuilt_answers.pkl"
# What the pages ask for when they open. One that is missing here still works; it is just slower the first time.
FIRST = """alerts attributes filters overview forecast hub/sources opportunities opportunities?limit=25 panel premium
plan?year=2027 share share?segment=All&region=All&attr=All stores?banner=All&region=All talking-points trade-spend
promotions/portfolio assortment?banner=ValuMax&attr=All availability?banner=All&attr=All
calendar?region=Ontario&year=2027 drivers?segment=Hamburger%20Buns forecast?scope=ours&by=total&attr=All
pricing?brand=Maple+Hearth&segment=White+Loaf quality/stream?banner=Lakeshore+Foods&region=Quebec
promotions?brand=Maple+Hearth&segment=Hamburger+Buns&market=Northway+Grocers+-+Ontario
sales?scope=ours sales?dim=banner&scope=ours sales?dim=banner&scope=ours&attr=All
scorecard?by=banner&weeks=4 scorecard?by=total&weeks=4""".split()


def path_for_model():
    """Beside the model it belongs to. Written by us and never uploaded, so safe to unpickle."""
    return db.model().with_suffix(".models.pkl")


def _fingerprint() -> str:
    return hashlib.sha256(db.model().read_bytes() + code_version().encode()).hexdigest()


def code_version() -> str:
    """The code and settings, whatever the data."""
    h = hashlib.sha256()
    files = [p for d in ("api", "growthlens", "sql", "config") for p in (config.ROOT / d).rglob("*")
             if p.suffix in (".py", ".sql", ".json", ".csv")]
    for p in sorted({*files, config.TUNED_PATH}):
        if p.exists():
            h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


INPUTS = ("dim_product", "dim_market", "dim_week", "dim_holiday", "fact_weather", "fact_market_sales")


def _inputs() -> str:
    """Everything the planner reads. A load of store sales, shipments or panel data leaves it as it was. The order of
    the rows doesn't count, because a rebuild may write them in another."""
    con = db.connect(read_only=True)
    try:
        rows = [con.execute(f"SELECT count(*), sum(hash(t)), bit_xor(hash(t)) FROM {name} t").fetchall()[0] for name in INPUTS]
    finally:
        con.close()
    return hashlib.sha256(repr((rows, company.settings(), code_version())).encode()).hexdigest()


def _swap(caches: dict, old: float, new: float) -> dict:
    """Each cache key holds the database's file time, which a deploy may change. The content is checked instead."""
    def key(k):
        return new if k == old else tuple(new if x == old else x for x in k) if isinstance(k, tuple) else k
    return {name: {key(k): v for k, v in c.items()} for name, c in caches.items()}


def _caches() -> dict:
    return {"switching": switching._CACHE, "events": analytics._PORTFOLIO_CACHE, "seasonal": seasonal._CACHE,
            "plan": planner._CACHE, "normal": planner._NORMAL, "index": seasonal._INDEX, "series": db._SERIES}


def _reuse(models: Path) -> bool:
    """Take over the finished models of the version that is live, if nothing they depend on has changed."""
    try:
        d = pickle.loads(models.read_bytes())
        if d["inputs"] != _inputs():
            return False
        ready = _swap(d["caches"], d["mtime"], db.model_key())
    except Exception:                                      # none there, or from another version: work them out
        return False
    for name, cache in _caches().items():
        cache.update(ready[name])
    return True


def save(earlier: Path | None = None) -> None:
    """Work out the models for this version, or take them over from an `earlier` one."""
    if not (earlier and _reuse(earlier)):
        planner.plan()
    path, mtime = path_for_model(), db.model_key()
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps({"fingerprint": _fingerprint(), "inputs": _inputs(), "mtime": mtime, "caches": _caches()}))
    tmp.replace(path)


def save_answers() -> None:
    """Ask for each page's first requests the way the web server would, and keep the replies."""
    from fastapi.testclient import TestClient
    os.environ["GL_AUTH"] = "off"                          # this process only: nobody is signed in during a build
    config.PUBLIC_DEMO = True
    from api import answers, main
    client = TestClient(main.app, headers={"x-api-key": main.API_KEY})
    for path in FIRST:
        if (r := client.get(f"/api/{path}")).status_code != 200:
            raise RuntimeError(f"/api/{path} failed with {r.status_code}: {r.text[:200]}")
    ANSWERS.write_bytes(pickle.dumps({"fingerprint": _fingerprint(), "answers": answers.SAVED}))


def load_answers() -> dict:
    try:
        d = pickle.loads(ANSWERS.read_bytes())
        return d["answers"] if d["fingerprint"] == _fingerprint() else {}
    except Exception:                                      # none saved, or unreadable: work them out when asked
        return {}


def forget_answers() -> None:
    """Somebody changed a tag or acknowledged something, so the saved answers are out of date."""
    ANSWERS.unlink(missing_ok=True)


_LOADED: dict = {}                   # the version whose models were last looked for


def load() -> bool:
    """True when the saved models match this data and code and are now in use."""
    if db.model().exists():
        _LOADED.clear()
        _LOADED[(str(db.model()), db.model_key())] = True
    path = path_for_model()
    if not path.exists():
        return False
    try:
        d = pickle.loads(path.read_bytes())
        if d["fingerprint"] != _fingerprint():
            return False
        ready = _swap(d["caches"], d["mtime"], db.model_key())
    except Exception:                         # another library version, or a half-written file: work it out again
        return False
    for name, cache in _caches().items():
        cache.update(ready[name])
    return True


@db.one_at_a_time_alone
def load_once() -> None:
    """Pick up the models that came with a version another program, or a rebuild, just made live."""
    key = (str(db.model()), db.model_key())
    if key not in _LOADED:
        load()


def ahead(model) -> str | None:
    """Work out the planner for a model that isn't live yet, so nobody waits for it later. It runs in a program of its
    own, so people using the app now aren't held up. Returns what went wrong, if anything; the model is fine without it."""
    if os.getenv("GL_WARM", "1") != "1":
        return None
    live = db.live().with_suffix(".models.pkl")
    try:
        r = subprocess.run([sys.executable, "-W", "ignore", "-m", "growthlens.prebuild", "--models-only", str(live)], cwd=config.ROOT, text=True,
                           capture_output=True, timeout=900, env={**os.environ, "GL_DB_PATH": str(model)})
    except (OSError, subprocess.TimeoutExpired) as e:
        return type(e).__name__
    return None if r.returncode == 0 else (r.stderr.strip().splitlines() or ["no message"])[-1]


if __name__ == "__main__":
    if not load():                            # the pipeline normally did this part already
        try:
            save(Path(sys.argv[2]) if len(sys.argv) > 2 else None)
        except company.NeedsData:             # no promotions in this company's data: nothing to work out
            raise SystemExit(0) from None
    if "--models-only" not in sys.argv:
        save_answers()
        from . import report                  # noqa: F401  matplotlib lists the fonts once, which is slow on a small server
        print(f"Saved {config.rel(path_for_model())} ({path_for_model().stat().st_size / 1e6:.1f} MB)")
