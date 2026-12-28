"""Back up what can't be rebuilt, and prove it can be restored.

    python -m growthlens.backup                      back up into GL_BACKUP_DIR, then test the backup
    python -m growthlens.backup check FILE           test an older one
    python -m growthlens.backup restore FILE FOLDER  unpack into a new, empty folder

The model isn't in it, because it is rebuilt from the files. The test does exactly that: it unpacks the backup into a
temporary folder, rebuilds, and compares 52-week sales, the latest week and the number of tags with what was live.
Files loaded on Your datasets are in it too, and the test opens each of them.

Point GL_BACKUP_DIR at another disk or a synced folder. A backup on the same disk is lost with it.
With GL_BACKUP_PASSWORD set the file is encrypted and includes the accounts. Without it the accounts are left out.
Keep the password somewhere else: without it an encrypted backup can't be opened by anyone.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

import duckdb

from . import anydata, anyview, auth, config, db, snapshots, state

KEEP = 14
MAGIC = b"GLBACKUP1"
FOLDERS = ("raw", "uploads", "held", "mappings", "runs")
FILES = ("company.json", "sku_aliases.csv", "alert_rules.json", "tuned.json")
MANIFEST = "manifest.json"


def _key(password: str, salt: bytes) -> bytes:
    return base64.urlsafe_b64encode(hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32))


def _headline() -> dict:
    """What a rebuild must reproduce."""
    out = {"tags": len(state.get("tags").get("attributes", []))}
    if config.DB_PATH.exists():
        with db.connect(read_only=True, path=db.live()) as con:
            week, dollars = con.execute("SELECT (SELECT max(week_ending) FROM dim_week), "
                                        "(SELECT sum(dollars) FROM v_sales WHERE l52_bucket = 'L52')").fetchall()[0]
        out.update(latest_week=str(week), dollars_l52=round(float(dollars or 0)))
    return out


def _dataset(folder: Path) -> dict[str, bytes]:
    """One dataset's files, all from the same moment. Somebody may add a file to it, or remove it, while it is read."""
    look = lambda: {p: (s.st_ino, s.st_size, s.st_mtime_ns) for p in sorted(folder.glob("[!.]*")) for s in [p.stat()]}
    for wait in (0.1, 0.5, 2, 5, 0):
        try:
            before = look()
            out = {f"datasets/{folder.name}/{p.name}": p.read_bytes() for p in before}
            if look() == before:
                return out
        except FileNotFoundError:
            pass
        if not (folder / "meta.json").exists():
            return {}                                      # removed meanwhile
        time.sleep(wait)
    raise ValueError(f"The dataset {folder.name} kept changing during the backup. Try again when nobody is adding to it")


def _bad_dataset() -> str | None:
    """Opens every dataset the way its page does. Says which one doesn't work, if any."""
    for meta in anydata.saved():
        folder = anydata.root() / meta["id"]
        try:
            with duckdb.connect() as con:
                rows = con.execute(f"SELECT sum(n) FROM read_parquet({anydata.lit(folder / 'facts.parquet')})").fetchone()[0]
                for part in meta.get("parts", []):         # needed to add to it, or to take a file out again
                    con.execute(f"SELECT count(d) FROM read_parquet({anydata.lit(folder / f'lines-{part["part"]}.parquet')})")
            anyview.view(meta["id"])
        except Exception as e:
            return f"The dataset {meta['name']} doesn't open after a restore: {type(e).__name__}"
        if rows != meta["used"]:
            return f"The dataset {meta['name']} would have {rows:,} rows after a restore, not {meta['used']:,}"
    return None


def _contents() -> dict[str, bytes]:
    paths = {f: config.DATA_DIR / f for f in FILES}
    for base, root in [(d, config.DATA_DIR / d) for d in FOLDERS] + [("reports", config.REPORT_DIR)]:
        paths |= {f"{base}/{p.relative_to(root).as_posix()}": p for p in root.rglob("*") if p.is_file()}
    out = {name: p.read_bytes() for name, p in paths.items() if p.is_file()}
    for meta in anydata.root().glob("[!.]*/meta.json"):
        out |= _dataset(meta.parent)
    with tempfile.TemporaryDirectory() as tmp:
        state.copy_to(Path(tmp) / "state.db")
        out["state.db"] = (Path(tmp) / "state.db").read_bytes()
    return out


def make(dest: Path) -> dict:
    dest = Path(dest).expanduser().absolute()
    if dest.is_relative_to(config.DATA_DIR):
        raise ValueError("Keep backups outside the data folder, best on another disk: whatever destroys one would destroy both")
    password = os.getenv("GL_BACKUP_PASSWORD", "")
    if password and len(password) < 12:
        raise ValueError("GL_BACKUP_PASSWORD needs at least 12 characters")
    with snapshots.one_at_a_time():                        # no file arrives and no model changes halfway through
        files, headline = _contents(), _headline()
    if password and (users := auth.load_users()):
        files["users.json"] = json.dumps(users, indent=2, sort_keys=True).encode()
    manifest = {"made_at": state.now(), "headline": headline, "files": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, body in {MANIFEST: json.dumps(manifest, indent=1).encode(), **files}.items():
            t = tarfile.TarInfo(name)
            t.size, t.mode = len(body), 0o600
            src = config.DATA_DIR / name                   # uploads load oldest first, so their times matter
            t.mtime = src.stat().st_mtime if src.exists() else datetime.now().timestamp()
            tar.addfile(t, io.BytesIO(body))
    body = buf.getvalue()
    if password:
        from cryptography.fernet import Fernet
        salt = os.urandom(16)
        body = MAGIC + salt + Fernet(_key(password, salt)).encrypt(body)
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"growthlens-backup-{datetime.now():%Y%m%d-%H%M%S}.tar.gz{'.enc' if password else ''}"
    tmp = out.with_name("." + out.name)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(body)
    os.replace(tmp, out)
    for old in sorted(dest.glob("growthlens-backup-*.tar.gz*"), reverse=True)[KEEP:]:
        old.unlink()
    return {"file": str(out), "files": len(files), "mb": round(len(body) / 1e6, 1), "encrypted": bool(password),
            "accounts": "users.json" in files, "datasets": sum(n.startswith("datasets/") and n.endswith("/meta.json") for n in files)}


def restore(file: Path, folder: Path) -> dict:
    """Unpack into an empty folder and check every file arrived whole. Returns the manifest."""
    folder = Path(folder).expanduser().absolute()
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} isn't empty. Restore into a new folder, look at it, then switch to it")
    body = Path(file).expanduser().read_bytes()
    if body.startswith(MAGIC):
        from cryptography.fernet import Fernet, InvalidToken
        n = len(MAGIC)
        try:
            body = Fernet(_key(os.getenv("GL_BACKUP_PASSWORD", ""), body[n:n + 16])).decrypt(body[n + 16:])
        except InvalidToken:
            raise ValueError("Wrong GL_BACKUP_PASSWORD, or the file is damaged") from None
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as tar:
            tar.extractall(folder, filter="data")          # refuses paths that lead outside the folder
        manifest = json.loads((folder / MANIFEST).read_text())
    except (tarfile.TarError, OSError, EOFError, ValueError) as e:
        raise ValueError(f"The backup can't be read: {type(e).__name__}") from None
    damaged = [n for n, h in manifest["files"].items()
               if not (folder / n).is_file() or hashlib.sha256((folder / n).read_bytes()).hexdigest() != h]
    if damaged:
        raise ValueError(f"Damaged or missing in the backup: {', '.join(damaged[:3])}")
    return manifest


def check(file: Path) -> str | None:
    """Restore into a temporary folder, rebuild, and compare. None when all is well, else what is wrong."""
    with tempfile.TemporaryDirectory(prefix="growthlens-restore-") as tmp:
        folder = Path(tmp) / "data"
        try:
            want = restore(file, folder)["headline"]
        except ValueError as e:
            return str(e)
        env = {k: v for k, v in os.environ.items() if k not in ("GL_DB_PATH", "GL_USERS_FILE", "GL_PUBLIC_DEMO", "GL_AUTH",
                                                              "GL_STATE_URL", "GL_LOCAL_DIR")}
        env |= {"GL_DATA_DIR": str(folder), "GL_WARM": "0", "PYTHONWARNINGS": "ignore"}
        steps = ["growthlens.pipeline"] if "latest_week" in want else []
        run = lambda *a: subprocess.run([sys.executable, *a], cwd=config.ROOT, env=env, text=True, capture_output=True, timeout=1800)
        for module in steps:
            if (r := run("-m", module)).returncode:
                return f"The restored files don't build: {r.stderr.strip().splitlines()[-1] if r.stderr.strip() else 'no message'}"
        answer = Path(tmp) / "answer.json"                 # not printed: DuckDB draws progress bars there when a query is slow
        r = run("-c", "import json, sys; from pathlib import Path; from growthlens import backup; "
                "Path(sys.argv[1]).write_text(json.dumps([backup._headline(), backup._bad_dataset()]))", str(answer))
        if r.returncode:
            return "The restored tags and history can't be read"
        got, bad = json.loads(answer.read_text())
        if bad:
            return bad
        wrong = [k for k in want if got.get(k) != want[k]]
        return None if not wrong else (f"After a restore, {', '.join(wrong)} would differ from what is live. If files or settings "
                                       "changed since the last load, press Re-run on Data health and back up again")


def run(dest: str | None = None) -> dict:
    dest = dest or os.getenv("GL_BACKUP_DIR")
    if not dest:
        raise ValueError("Set GL_BACKUP_DIR to a folder outside the data folder, best on another disk")
    out = make(Path(dest))
    out["problem"] = check(Path(out["file"]))
    with state.edit("last_backup") as doc:
        doc.clear()
        doc.update(at=state.now(), file=out["file"], problem=out["problem"])
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m growthlens.backup", description="Back up and restore")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("check").add_argument("file", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("file", type=Path)
    r.add_argument("folder", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "restore":
            m = restore(a.file, a.folder)
            print(f"Restored {len(m['files'])} files from {m['made_at'].replace('T', ' ')} into {a.folder}.\n"
                  f"Start the app on it with: make real DATA={a.folder}")
            return
        if a.cmd == "check":
            problem = check(a.file)
        else:
            out = run()
            problem = out["problem"]
            with_sets = f", with {out['datasets']} from Your datasets" if out["datasets"] else ""
            print(f"Backed up {out['files']} files{with_sets} ({out['mb']} MB{', encrypted' if out['encrypted'] else ''}) to {out['file']}")
            if auth.load_users() and not out["accounts"]:
                print("Accounts were left out. Set GL_BACKUP_PASSWORD to encrypt the backup and include them.")
    except (ValueError, OSError) as e:
        raise SystemExit(f"Not done: {e}") from None
    if problem:
        raise SystemExit(f"The restore test FAILED: {problem}")
    print("Restore test passed: the backup rebuilds to the same numbers.")


if __name__ == "__main__":
    main()
