"""Loads that run in a program of their own, so a page can start one, show how far it is, and be closed meanwhile.

The app writes down what to do (state.db, "load") and starts `python -m growthlens.loads ID`. That program does the work
and notes each step. It outlives the page and a restart of the app, and gives its memory back when it ends. If it
dies, the live numbers haven't changed, and an uploaded file goes back to where it was (growthlens/snapshots.py).

One load at a time. The last one is remembered until the next starts or somebody closes its message.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from . import audit, config, pipeline, shared, snapshots, state

BEAT = 3                    # seconds between signs of life
SILENT = 30                 # no sign for this long means it died: the computer restarted, or it ran out of memory
STOPPED = "It stopped before it finished, so nothing changed. Try again"
HELD = "Not published, because the numbers look wrong. {}. The old numbers are still live."


class AlreadyRunning(ValueError):
    pass


def perform(job: dict, tell=lambda step: None) -> dict:
    """Do what `job` says and log it. Used by the worker, and by the API for programs that want to wait for the answer."""
    who, note = job["who"], job.get("note", "")
    if job["kind"] == "rebuild":
        out = pipeline.run(note, who, tell=tell)
        audit.log("pipeline_run", who, run_id=out["run_id"], issues=out["issues"])
        return out
    dest = config.UPLOAD_DIR / job["source_type"] / job["save_as"]
    out = pipeline.run(note, who, add=[(Path(job["upload"]), dest)], tell=tell)
    audit.log("file_loaded", who, file=job["file"], source_type=job["source_type"], saved_to=config.rel(dest),
              run_id=out["run_id"], **({"approved_gap": job["gap"]} if job.get("gap") else {}))
    return {"saved_to": config.rel(dest), "pipeline": out}


def _public(job: dict) -> dict | None:
    if not job:
        return None
    now, last = state.clock(), state.get("last_load")
    out = {k: job.get(k) for k in ("id", "kind", "who", "file", "status", "step", "error", "result", "started_at")}
    return {**out, "seconds": round((job.get("ended") or now) - job["began"]), "steps": list(pipeline.STEPS),
            "usual_seconds": last["seconds"] if last.get("result") == "published" else None}


def _dead(job: dict) -> bool:
    return job.get("status") == "running" and state.clock() - job["beat"] > SILENT


def _bury(job_id: str) -> None:
    """The program for this load is gone: say so, and put its file back."""
    with state.edit("load") as job:
        if job.get("id") != job_id or job["status"] != "running":
            return
        job.update(status="failed", error=STOPPED, ended=job["beat"])
    pipeline.record("failed", job["beat"] - job["began"])
    with snapshots.one_at_a_time(wait=False):              # taking the lock tidies up; if another load has it, that one did
        pass


def current() -> dict | None:
    job = state.get("load")
    if _dead(job):
        _bury(job["id"])
        job = state.get("load")
    return _public(job)


def running() -> bool:
    return (current() or {}).get("status") == "running"


def waiting_upload() -> str | None:
    """The upload that a running or held load still needs, so tidying old uploads leaves it alone."""
    job = state.get("load")
    return Path(job["upload"]).name if job.get("upload") and job["status"] in ("running", "held") else None


def start(kind: str, who: str, **what) -> dict:
    current()                                              # notices one that died, which would otherwise block this
    now = state.clock()
    with state.edit("load") as job:
        if job.get("status") == "running":
            raise AlreadyRunning(f"{job['who']} is loading data already. Wait for that to finish, then try again")
        job.clear()
        job.update(id=uuid.uuid4().hex[:10], kind=kind, who=who, status="running", step=None, beat=now, began=now,
                   started_at=state.now(), **what)
        out = _public(job)
    log = config.RUNS_DIR / "last_load.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        with log.open("w") as fh:
            p = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "growthlens.loads", out["id"]], cwd=config.ROOT,
                                 stdin=subprocess.DEVNULL, stdout=fh, stderr=fh, start_new_session=True)
    except OSError:
        _bury(out["id"])
        raise
    threading.Thread(target=lambda: (p.wait(), _bury(out["id"])), daemon=True).start()     # notices a crash at once
    return out


def approve(job_id: str, note: str, who: str) -> dict:
    """Publish the held load after all, with a reason. The model is built again, on the files as they are now."""
    job = state.get("load")
    if job.get("id") != job_id or job["status"] != "held":
        raise KeyError(job_id)
    if job.get("upload") and not Path(job["upload"]).exists():
        raise KeyError(job_id)
    if not note.strip():
        raise ValueError("Say why the numbers are right")
    return start(job["kind"], who, note=note, **{k: job[k] for k in ("upload", "file", "source_type", "save_as", "gap") if k in job})


def dismiss(job_id: str) -> None:
    with state.edit("load") as job:
        if job.get("id") == job_id and job["status"] != "running":
            job.clear()


def work(job_id: str) -> None:
    """The separate program."""
    if hasattr(os, "nice"):
        os.nice(5)                                         # pages come first
    job = state.get("load")
    if job.get("id") != job_id or job["status"] != "running":
        return

    def note(**changes) -> None:
        now = state.clock()
        with state.edit("load") as doc:
            if doc.get("id") == job_id:                    # not if somebody has started another since
                doc.update(beat=now, **changes)

    done = threading.Event()

    def beat() -> None:
        while not done.wait(BEAT):
            try:
                note()
            except shared.Unavailable:                     # the shared database may be back before anyone misses a beat
                pass

    alive = threading.Thread(target=beat, daemon=True)
    alive.start()
    try:
        end = {"status": "done", "result": perform(job, lambda step: note(step=step))}
    except snapshots.Held as e:
        end = {"status": "held", "error": HELD.format(e)}
    except Exception as e:
        import traceback
        traceback.print_exc()                              # into runs/last_load.log
        end = {"status": "failed", "error": f"Load failed, nothing changed: {e}"}
    done.set()
    alive.join()
    note(ended=state.clock(), **{"error": None, **end})


if __name__ == "__main__":
    work(sys.argv[1])
