"""The Monday run: load whatever is in the inbox, rebuild, check, report.

    make weekly        (or: python -m growthlens.weekly)

1. Each file in data/inbox/ is matched to a saved column mapping (from the Data hub).
   A file with a new layout is auto-mapped only if every required field matches with
   high confidence; otherwise it stays in the inbox and is listed under "needs mapping".
   So does a file where no row can be used, or with dates that can't be right (growthlens/filecheck.py says why).
2. Matched files move to data/uploads/<type>/. Overlapping keys: the newest file wins.
3. The pipeline rebuilds the model, runs the checks and updates the issue register.
4. The weekly report (PDF + Excel) is built, with a "since the last report" section.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime

from . import company, config, filecheck, mapping, pipeline, report, snapshots


def _check(path, proposal: dict) -> dict:
    """How many of the file's rows the current model could use (all of them if there is no model yet)."""
    if not config.DB_PATH.exists():
        return {"rows": 1, "usable": 1, "problems": []}
    return filecheck.check(mapping.apply_mapping(mapping.read_any(path), proposal), proposal["source_type"])


def _unusable(path, proposal: dict, result: dict) -> dict:
    return {"file": path.name, "reason": "none of its rows can be used: " + " ".join(filecheck.lines(result)[1:]),
            "best_guess": proposal["source_type"], "missing": []}


def sort_inbox() -> dict:
    config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
    moved, waiting = [], []

    def held(p, proposal: dict) -> bool:
        h = filecheck.holds(mapping.apply_mapping(mapping.read_any(p), proposal), proposal["source_type"])
        if h["hold"]:
            fix = ". If they are right, load it on Sources and mapping and confirm there" if h["approvable"] else ""
            waiting.append({"file": p.name, "reason": "held: " + ". ".join(h["hold"]) + fix,
                            "best_guess": proposal["source_type"], "missing": []})
        return bool(h["hold"])

    for p in sorted(config.INBOX_DIR.iterdir()):
        if p.name.startswith(".") or p.suffix.lower() not in (".csv", ".xlsx"):
            continue
        cols = list(mapping.read_any(p).columns)
        proposal = mapping.load_saved(cols)
        how = "saved mapping"
        if proposal is None:
            guess = mapping.detect(cols)
            confident = not guess["missing_required"] and min(
                m["confidence"] for m in guess["mapping"].values()) >= 0.9
            if not confident:
                waiting.append({"file": p.name, "reason": "new layout; map it once in the Data hub",
                                "best_guess": guess["source_type"], "missing": guess["missing_required"]})
                continue
            result = _check(p, guess)
            if not result["usable"]:
                waiting.append(_unusable(p, guess, result))
                continue
            if held(p, guess):
                continue
            mapping.save_mapping(cols, guess)
            proposal, how = guess, "auto-mapped with high confidence and saved"
        if how == "saved mapping":
            result = _check(p, proposal)
            if not result["usable"]:
                waiting.append(_unusable(p, proposal, result))
                continue
            if held(p, proposal):
                continue
        dest_dir = config.UPLOAD_DIR / proposal["source_type"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{datetime.now():%Y%m%d-%H%M%S}_{p.name}"
        shutil.move(p, dest)
        moved.append({"file": p.name, "source_type": proposal["source_type"], "mapping": how,
                      "saved_to": config.rel(dest)})
    return {"loaded": moved, "needs_mapping": waiting}


def run() -> dict:
    if not config.DB_PATH.exists() and not config.IS_DEMO:
        raise company.NeedsData(f"Nothing is loaded for {company.settings()['name']} yet. Start the app and load the market "
                                "data on Sources and mapping, then use the inbox")
    inbox = sort_inbox()
    try:
        checks = pipeline.run()
    except Exception:                          # the old model is untouched; don't let a bad file spoil the next run too
        for f in inbox["loaded"]:
            shutil.move(config.OUT_ROOT / f["saved_to"], config.INBOX_DIR / f["file"])
        raise
    rep = report.run()
    return {"inbox": inbox, "checks": checks,
            "report": {k: rep[k] for k in ("week", "pdf", "xlsx", "since_last", "alerts")}}


if __name__ == "__main__":
    try:
        out = run()
    except snapshots.Held as e:
        raise SystemExit(f"Not published, because the numbers look wrong. {e}.\nThe old numbers are still live and the files are "
                         "back in the inbox. If they are right, load them on Sources and mapping and confirm there") from None
    except ValueError as e:
        raise SystemExit(str(e)) from None
    print(json.dumps(out, indent=2, default=str))
