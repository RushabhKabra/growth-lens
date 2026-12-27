"""A Postgres server for the tests: the one in GL_TEST_POSTGRES_URL (CI), or a throwaway one started from the programs on
this computer. Each caller gets an empty database of its own."""
import glob
import os
import shutil
import subprocess
import tempfile
import uuid
from contextlib import contextmanager


@contextmanager
def server():
    if url := os.getenv("GL_TEST_POSTGRES_URL"):
        yield url
        return
    found = shutil.which("initdb") or next(iter(sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"), reverse=True)), None)
    if not found:
        raise RuntimeError("These tests need Postgres: install it, or set GL_TEST_POSTGRES_URL")
    bin_, folder = os.path.dirname(found), tempfile.mkdtemp(prefix="gl-pg-")
    who = {}
    if os.geteuid() == 0:                                  # Postgres refuses to run as root
        shutil.chown(folder, "postgres", "postgres")
        who = {"user": "postgres", "group": "postgres", "extra_groups": []}
    run = lambda *a: subprocess.run([f"{bin_}/{a[0]}", *a[1:]], cwd=folder, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **who)
    run("initdb", "-D", f"{folder}/db", "-U", "gl", "-A", "trust", "--no-sync")
    run("pg_ctl", "-D", f"{folder}/db", "-w", "-l", f"{folder}/log", "-o", f"-k {folder} -c listen_addresses='' -c fsync=off", "start")
    try:
        yield f"postgresql://gl@/postgres?host={folder}"
    finally:
        run("pg_ctl", "-D", f"{folder}/db", "-m", "immediate", "stop")
        shutil.rmtree(folder, ignore_errors=True)


def new_database(url: str) -> str:
    import psycopg
    name = f"gl_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(url, autocommit=True) as con:
        con.execute(f"CREATE DATABASE {name}")
    head, _, options = url.partition("?")
    return head.rsplit("/", 1)[0] + f"/{name}" + (f"?{options}" if options else "")
