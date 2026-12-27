"""Numbered versions of the model, and the check a new one must pass before anybody sees it.

    python -m growthlens.snapshots list
    python -m growthlens.snapshots use 20261226-070012-345 --note "wrong units from Lakeshore"

Each rebuild makes data/snapshots/<run>.duckdb, with its promotion models beside it. data/growth_lens.duckdb is a link
to the live one, so going live, and going back, is one step. The last five are kept.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import duckdb

from . import audit, config, db, register, shared, state

try:
    import fcntl
except ImportError:
    fcntl = None

KEEP = 5
# [Assumption] Not yet tuned on a real vendor's restatements.
MAX_CHANGE = 0.20          # how far a week already loaded may move
MAX_JUMP = 3.0             # how far a new week may be from the retailer's usual week, either way
MAX_ISSUES = 3.0           # how many times more issues than before, once there are also MIN_MORE more
MIN_MORE = 20


class Held(ValueError):
    """The new model was built but isn't live, because its numbers look wrong. A person may publish it with a note."""


_LOCK = threading.Lock()


@contextmanager
def one_at_a_time(wait: bool = True):
    """One rebuild, rollback or backup at a time, whichever program asks: the app, `make weekly` or a scheduled job.
    The others wait. The system frees the lock if its holder dies, so a crash can't leave it stuck. Whoever takes it
    next first puts back the files of a load that died. With wait=False, gives False at once if somebody has it."""
    if not _LOCK.acquire(blocking=wait):
        yield False
        return
    try:
        if shared.on():
            with shared.exclusive(wait) as mine:
                if mine:
                    take_back_files()
                yield mine
            return
        if fcntl is None:                                  # Windows: one program at a time is up to the user
            take_back_files()
            yield True
            return
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with config.DB_PATH.with_suffix(".lock").open("w") as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError:
                yield False
                return
            take_back_files()
            yield True
    finally:
        _LOCK.release()


def bring_in(files: list[tuple[Path, Path]]) -> None:
    """Move new files in for the build. Written down first, so they can be taken back even if this program dies."""
    with state.edit("bringing_in") as doc:
        doc["files"] = [[str(a.absolute()), str(b.absolute())] for a, b in files]
    for a, b in files:
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(a, b)


def keep_files() -> None:
    with state.edit("bringing_in") as doc:
        doc.clear()


def take_back_files() -> None:
    """The load they came with isn't live: put them back where they were."""
    files = state.get("bringing_in").get("files")
    if not files:
        return
    live = {(f["source_type"], f["file"]) for s in listing() if s["live"] for f in s["files"]}
    for a, b in ((Path(a), Path(b)) for a, b in files):
        if b.exists() and (b.parent.name, b.name) not in live:          # it may have died just after going live
            a.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(b, a)
    keep_files()


def folder() -> Path:
    return config.DB_PATH.parent / "snapshots"


def _all() -> list[Path]:
    """Newest first. The file being built starts with a dot."""
    return sorted((p for p in folder().glob("*.duckdb") if not p.name.startswith(".")), key=lambda p: p.stem, reverse=True)


# ------------------------------------------------------------------ the check before publishing
def problems(new: Path) -> list[str]:
    """Why the new model shouldn't go live as it is, compared with the live one. No sales figures, only percentages."""
    if not config.DB_PATH.exists():
        return []
    con = duckdb.connect()
    try:
        for name, path in (("old", db.live()), ("new", new)):
            con.execute(f"ATTACH '{str(path).replace(chr(39), chr(39) * 2)}' AS {name} (READ_ONLY)")
        for name in ("old", "new"):                        # what the pages add up: sales of products in the list
            con.execute(f"""CREATE TEMP TABLE {name}_s AS SELECT f.week_ending AS w, f.market AS m, f.upc AS u, sum(f.dollars) AS d
                            FROM {name}.fact_market_sales f JOIN {name}.dim_product p ON p.upc = f.upc GROUP BY ALL""")
        one = lambda sql: con.execute(sql).fetchall()[0]
        out = []
        was, now = one("SELECT (SELECT max(w) FROM old_s), (SELECT max(w) FROM new_s)")
        if was and (now is None or now < was):
            out.append(f"The latest week would go back from {was} to {now or 'nothing'}")
        # the items and retailers loaded before; new ones may add as much as they like
        moved = con.execute("""SELECT w, sum(coalesce(n.d, 0)) / sum(o.d) - 1 AS chg FROM old_s o LEFT JOIN new_s n USING (w, m, u)
                               GROUP BY 1 HAVING sum(o.d) > 0 AND abs(chg) > ? ORDER BY abs(chg) DESC, w""", [MAX_CHANGE]).fetchall()
        if moved:
            w, chg = moved[0]
            out.append(f"Sales already loaded would change by more than {MAX_CHANGE:.0%} in {len(moved)} "
                       f"week{'s' if len(moved) > 1 else ''}, most in the week ending {w} ({chg:+,.0%})")
        jumps = con.execute("""
            WITH t AS (SELECT m, w, sum(d) AS d FROM new_s WHERE m IN (SELECT m FROM old_s) GROUP BY ALL),
            last AS (SELECT max(w) AS w FROM old_s),
            usual AS (SELECT m, median(d) AS d FROM t, last WHERE t.w <= last.w AND t.w > last.w - INTERVAL 56 DAY GROUP BY m)
            SELECT t.m, t.w, t.d / u.d AS x FROM t JOIN usual u USING (m), last
            WHERE t.w > last.w AND u.d > 0 AND (x > ? OR x < 1 / ?) ORDER BY abs(ln(greatest(x, 1e-9))) DESC, t.m""",
                            [MAX_JUMP, MAX_JUMP]).fetchall()
        if jumps:
            m, w, x = jumps[0]
            more = f", and {len(jumps) - 1} more like it" if len(jumps) > 1 else ""
            out.append(f"{m} in the week ending {w} is {x:,.1f} times its usual week{more}. Check the units, or whether "
                       "the file is complete")
        a, b = one("SELECT (SELECT count(*) FROM old.dq_issues), (SELECT count(*) FROM new.dq_issues)")
        kinds = one("SELECT (SELECT count(DISTINCT source_type) FROM old.load_log), (SELECT count(DISTINCT source_type) FROM new.load_log)")
        if b > MAX_ISSUES * a and b - a >= MIN_MORE and kinds[1] <= kinds[0]:      # a first POS file brings checks of its own
            out.append(f"Data issues would go from {a} to {b}")
        return out
    finally:
        con.close()


# ------------------------------------------------------------------ going live
def _info_path(p: Path) -> Path:
    return p.with_suffix(".json")


def _describe(p: Path) -> dict:
    con = db.connect(read_only=True, path=p)
    try:
        week, issues = con.execute("SELECT (SELECT max(week_ending) FROM dim_week), (SELECT count(*) FROM dq_issues)").fetchall()[0]
        files = con.execute("SELECT file, source_type FROM load_log").fetchall()
    finally:
        con.close()
    return {"built_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"), "latest_week": str(week),
            "issues": issues, "files": [{"file": f, "source_type": t} for f, t in files]}


def publish(p: Path, **extra) -> None:
    """Make this snapshot the live model. The caller holds one_at_a_time()."""
    if config.DB_PATH.exists() and not config.DB_PATH.is_symlink():       # from before 0.18: keep it to go back to
        t = config.DB_PATH.stat().st_mtime
        old = folder() / f"{datetime.fromtimestamp(t):%Y%m%d-%H%M%S}-000.duckdb"
        if not any(s.stat().st_mtime == t for s in _all()):
            shutil.copy2(config.DB_PATH, old)
            _info_path(old).write_text(json.dumps(_describe(old), indent=1))
    if extra or not _info_path(p).exists():
        _info_path(p).write_text(json.dumps({**_describe(p), **extra}, indent=1, default=str))
    con = db.connect(read_only=True, path=p)
    try:
        issues = con.execute("SELECT * FROM dq_issues").df()
    finally:
        con.close()
    if shared.on():
        shared.set_live(p.stem)
    link = config.DB_PATH.with_suffix(".next")
    link.unlink(missing_ok=True)
    try:
        link.symlink_to(os.path.relpath(p, config.DB_PATH.parent))
    except OSError:                                        # Windows without the right to make links
        shutil.copy2(p, link)
    os.replace(link, config.DB_PATH)
    register.sync(issues, p.stem)
    for s in _all()[KEEP:]:
        if s != db.live():
            for f in (s, _info_path(s), s.with_suffix(".models.pkl")):
                f.unlink(missing_ok=True)


def listing() -> list[dict]:
    live = db.live()
    out = []
    for p in _all():
        info = json.loads(_info_path(p).read_text()) if _info_path(p).exists() else _describe(p)
        out.append({"id": p.stem, "live": p == live, **info})
    return out


def _uploads(root: Path) -> dict[tuple[str, str], Path]:
    return {(p.parent.name, p.name): p for p in root.glob("*/*") if p.is_file()} if root.exists() else {}


def use(snapshot: str, note: str, who: str) -> dict:
    """Go back (or forward) to a kept version. Uploaded files it didn't have move to data/held/, or the next rebuild
    would bring the problem straight back; files it did have come back from there."""
    note = (note or "").strip()[:300]
    if not note:
        raise ValueError("Say why, for the activity log")
    with one_at_a_time():
        p = next((s for s in _all() if s.stem == snapshot), None)
        if p is None:
            raise KeyError(snapshot)
        info = next(s for s in listing() if s["id"] == snapshot)
        had = {(f["source_type"], f["file"]) for f in info["files"]}
        held_dir = config.DATA_DIR / "held"
        put_aside, brought_back = [], []
        for key, f in _uploads(config.UPLOAD_DIR).items():
            if key not in had:
                _move(f, held_dir / key[0], put_aside)
        for key, f in _uploads(held_dir).items():
            if key in had:
                _move(f, config.UPLOAD_DIR / key[0], brought_back)
        publish(p)
    out = {"id": snapshot, "latest_week": info["latest_week"], "put_aside": put_aside, "brought_back": brought_back}
    audit.log("version_changed", who, note=note, **out)
    return out


def _move(f: Path, to: Path, names: list[str]) -> None:
    to.mkdir(parents=True, exist_ok=True)
    shutil.move(f, to / f.name)
    names.append(f.name)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m growthlens.snapshots", description="Versions of the model")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    u = sub.add_parser("use", help="make a kept version the live one")
    u.add_argument("id")
    u.add_argument("--note", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for s in listing():
            print(f"{'live' if s['live'] else '    '}  {s['id']}  to week ending {s['latest_week']}  "
                  f"{s['issues']} issues  {len(s['files'])} files")
        return
    try:
        out = use(a.id, a.note, "command line")
    except (KeyError, ValueError) as e:
        raise SystemExit(f"Not done: {'no such version ' if isinstance(e, KeyError) else ''}{e}") from None
    print(f"Live: {out['id']}. " + (f"Put aside in {config.rel(config.DATA_DIR / 'held')}: {', '.join(out['put_aside'])}"
                                    if out["put_aside"] else "No files were put aside."))


if __name__ == "__main__":
    main()
