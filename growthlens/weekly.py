"""The Monday run: load whatever is in the inbox, rebuild, check, report.

    make weekly        (or: python -m growthlens.weekly)

1. Each file in data/inbox/ is matched to a saved column mapping (from the Data hub).
   A file with a new layout is auto-mapped only if every required field matches with
   high confidence; otherwise it stays in the inbox and is listed under "needs mapping".
2. Matched files move to data/uploads/<type>/. Overlapping keys: the newest file wins.
3. The pipeline rebuilds the model, runs the checks and updates the issue register.
4. The weekly report (PDF + Excel) is built, with a "since the last report" section.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime

from . import config, mapping, pipeline, report


def sort_inbox() -> dict:
    config.INBOX_DIR.mkdir(parents=True, exist_ok=True)
    moved, waiting = [], []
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
            mapping.save_mapping(cols, guess)
            proposal, how = guess, "auto-mapped with high confidence and saved"
        dest_dir = config.UPLOAD_DIR / proposal["source_type"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{datetime.now():%Y%m%d-%H%M%S}_{p.name}"
        shutil.move(p, dest)
        moved.append({"file": p.name, "source_type": proposal["source_type"], "mapping": how,
                      "saved_to": config.rel(dest)})
    return {"loaded": moved, "needs_mapping": waiting}


def run() -> dict:
    inbox = sort_inbox()
    checks = pipeline.run()
    rep = report.run()
    return {"inbox": inbox, "checks": checks,
            "report": {k: rep[k] for k in ("week", "pdf", "xlsx", "since_last", "alerts")}}


if __name__ == "__main__":
    out = run()
    print(json.dumps(out, indent=2, default=str))
