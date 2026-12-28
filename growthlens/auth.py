"""Per-person sign-in for a shared deploy: accounts, roles and signed session cookies.

Off by default (local use). Turn it on with GL_AUTH=accounts and a GL_SESSION_SECRET of at least
32 characters; add people with the command line below. Nothing here talks to an outside service.

Roles, each including the one before:
    viewer   reads every page and asks questions (the SQL is read-only)
    analyst  also loads files, runs the pipeline, builds reports and exports, acknowledges issues
    admin    also reads the audit log

Accounts live in data/users.json (ignored by git): user name, role, and a scrypt hash of the
password with its own salt. Passwords are never stored or logged. A session is a cookie holding
the user name, an expiry and the account's session number, signed with HMAC-SHA256. The role is
read from the accounts file on every request, so a role change or a removed account takes effect
at once; changing a password bumps the session number, which signs out that person everywhere.

    python -m growthlens.auth add NAME --role analyst     asks for the password twice
    python -m growthlens.auth passwd NAME                 new password, signs them out everywhere
    python -m growthlens.auth role NAME viewer
    python -m growthlens.auth remove NAME
    python -m growthlens.auth list
(--password-stdin reads the password from standard input instead, for scripts.)

With several API servers (growthlens/shared.py) the accounts and the count of failed sign-ins are in
Postgres. On one server the count is in the API's memory. Single sign-on through Microsoft Entra ID,
Google or another OpenID Connect provider is in growthlens/sso.py; it signs people in to these same
accounts.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import config, shared

ROLES = ("viewer", "analyst", "admin")
COOKIE = "gl_session"
SESSION_HOURS = 12
MIN_PASSWORD = 6
MAX_FAILS, FAIL_WINDOW_S = 5, 15 * 60            # one visitor on one user name
MAX_FAILS_WIDE = 50                              # one user name from anywhere, or one address on any names
USERS_PATH = Path(os.getenv("GL_USERS_FILE") or config.DATA_DIR / "users.json")      # an empty value means the default
_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}
_LOCK = threading.Lock()
_FAILS: dict[str, list[float]] = {}


def mode() -> str:
    return os.getenv("GL_AUTH", "off").strip().lower()


def enabled() -> bool:
    return mode() == "accounts"


def secret() -> bytes:
    s = os.getenv("GL_SESSION_SECRET", "")
    if len(s) < 32:
        raise RuntimeError("GL_AUTH=accounts needs GL_SESSION_SECRET of at least 32 characters "
                           "(for example: python -c 'import secrets; print(secrets.token_urlsafe(48))')")
    return s.encode()


# ------------------------------------------------------------------ passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${h.hex()}"


def _verify(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, want = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except ValueError:
        return False
    return hmac.compare_digest(got.hex(), want)


_DUMMY = hash_password(secrets.token_urlsafe(16))     # same work for unknown names, so timing says nothing


# ------------------------------------------------------------------ accounts file
def load_users() -> dict:
    if shared.on():
        return shared.get("accounts")
    if not USERS_PATH.exists():
        return {}
    return json.loads(USERS_PATH.read_text())


def _save(users: dict) -> None:
    USERS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = USERS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, indent=2, sort_keys=True))
    os.chmod(tmp, 0o600)
    tmp.replace(USERS_PATH)


@contextmanager
def _editing():
    """The accounts, saved at the end unless something fails."""
    if shared.on():
        with shared.edit("accounts") as users:
            yield users
        return
    with _LOCK:
        users = load_users()
        yield users
        _save(users)


def _check_email(email: str | None) -> None:
    if email is not None and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise ValueError("email: one address, like name@example.com")


def _check_new(name: str, password: str | None, role: str | None) -> None:
    if not _NAME.match(name):
        raise ValueError("user name: 2-40 characters, lower-case letters, digits, '.', '_' or '-'")
    if password is not None and len(password) < MIN_PASSWORD:
        raise ValueError(f"password: at least {MIN_PASSWORD} characters")
    if role is not None and role not in ROLES:
        raise ValueError(f"role: one of {', '.join(ROLES)}")


def add_user(name: str, password: str | None, role: str = "viewer", email: str | None = None) -> None:
    """password None: the account signs in only through single sign-on (growthlens/sso.py)."""
    _check_new(name, password, role)
    _check_email(email)
    with _editing() as users:
        if name in users:
            raise ValueError(f"{name} already exists")
        if email and any(u.get("email", "").lower() == email.lower() for u in users.values()):
            raise ValueError(f"another account already has {email}")
        users[name] = {"role": role, "hash": hash_password(password) if password else "", "session": 1,
                       "created": time.strftime("%Y-%m-%d"), **({"email": email.lower()} if email else {})}


def bind_sso(name: str, subject: str) -> None:
    """Tie an account to the provider's user ID at its first single sign-on."""
    with _editing() as users:
        users[name]["sso_sub"] = subject


def set_password(name: str, password: str) -> None:
    _check_new(name, password, None)
    with _editing() as users:
        u = users[name]
        u["hash"], u["session"] = hash_password(password), u.get("session", 1) + 1


def set_role(name: str, role: str) -> None:
    _check_new(name, None, role)
    with _editing() as users:
        users[name]["role"] = role


def remove_user(name: str) -> None:
    with _editing() as users:
        users.pop(name)


# ------------------------------------------------------------------ sign-in
def _keys(name: str, client: str) -> dict[str, int]:
    """What a failed sign-in counts against, and how many each allows. The tight limit is for one visitor on one
    name, so a stranger's guesses don't lock the owner out. The wide ones stop guessing from many addresses, and
    still hold if the host doesn't pass on the visitor's address."""
    return {f"pair:{name}|{client}": MAX_FAILS, f"user:{name}": MAX_FAILS_WIDE, f"addr:{client}": MAX_FAILS_WIDE}


def _too_many(keys: dict[str, int]) -> bool:
    if shared.on():
        counts = shared.failed(list(keys), FAIL_WINDOW_S)
        return any(counts.get(k, 0) >= most for k, most in keys.items())
    now = time.time()
    with _LOCK:
        for k in keys:
            _FAILS[k] = [t for t in _FAILS.get(k, []) if now - t < FAIL_WINDOW_S]
        return any(len(_FAILS[k]) >= most for k, most in keys.items())


def _failed(keys: dict[str, int]) -> None:
    if shared.on():
        return shared.add_failed(list(keys), FAIL_WINDOW_S)
    with _LOCK:
        if len(_FAILS) > 10_000:                     # made-up names and addresses mustn't fill the memory
            old = time.time() - FAIL_WINDOW_S
            for k in [k for k, t in _FAILS.items() if not t or t[-1] < old]:
                del _FAILS[k]
        for k in keys:
            _FAILS.setdefault(k, []).append(time.time())


def check_password(name: str, password: str, client: str = "") -> dict:
    """{"ok": True, "user", "role"} or {"ok": False, "reason": "wrong" | "locked"}. Same answer for an
    unknown name and a wrong password."""
    name = (name or "").strip().lower()
    keys = _keys(name, client)
    if _too_many(keys):
        return {"ok": False, "reason": "locked"}
    u = load_users().get(name)
    stored = u["hash"] if u and u.get("hash") else _DUMMY            # same work for single-sign-on-only accounts
    good = _verify(password or "", stored) and u is not None and bool(u.get("hash"))
    if not good:
        _failed(keys)
        return {"ok": False, "reason": "wrong"}
    if shared.on():
        shared.forget_failed(f"pair:{name}|{client}")
    else:
        with _LOCK:
            _FAILS.pop(f"pair:{name}|{client}", None)
    return {"ok": True, "user": name, "role": u["role"]}


# ------------------------------------------------------------------ sessions
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def sign(payload: dict, purpose: bytes = b"") -> str:
    """payload.signature. The purpose is part of what is signed, so a token made for one can't be used for another."""
    body = json.dumps(payload, separators=(",", ":")).encode()
    return f"{_b64(body)}.{_b64(hmac.new(secret(), purpose + body, hashlib.sha256).digest())}"


def unsign(token: str | None, purpose: bytes = b"", now: float | None = None) -> dict | None:
    """The payload when the signature is ours and it hasn't expired, else None."""
    if not token or "." not in token:
        return None
    try:
        body, sig = (base64.urlsafe_b64decode(x + "=" * (-len(x) % 4)) for x in token.split(".", 1))
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(sig, hmac.new(secret(), purpose + body, hashlib.sha256).digest()):
        return None
    d = json.loads(body)
    return d if d.get("exp", 0) >= (now or time.time()) else None


def make_session(name: str, now: float | None = None) -> str:
    return sign({"u": name, "exp": int((now or time.time()) + SESSION_HOURS * 3600), "s": load_users()[name].get("session", 1)})


def read_session(token: str | None, now: float | None = None) -> dict | None:
    """{"user", "role"} for a valid, unexpired session of an account that still exists, else None."""
    d = unsign(token, now=now)
    u = d and load_users().get(d.get("u"))
    if not u or u.get("session", 1) != d.get("s"):
        return None
    return {"user": d["u"], "role": u["role"]}


def allows(role: str | None, needed: str) -> bool:
    return role in ROLES and ROLES.index(role) >= ROLES.index(needed)


# ------------------------------------------------------------------ command line
def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    a, b = getpass.getpass("Password: "), getpass.getpass("Again: ")
    if a != b:
        raise SystemExit("The two passwords differ.")
    return a


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m growthlens.auth", description="Growth Lens accounts")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("name")
    a.add_argument("--role", default="viewer", choices=ROLES)
    a.add_argument("--password-stdin", action="store_true")
    a.add_argument("--email", help="for single sign-on: the address the provider signs them in with")
    a.add_argument("--sso-only", action="store_true", help="no password; sign in through the provider only")
    p = sub.add_parser("passwd")
    p.add_argument("name")
    p.add_argument("--password-stdin", action="store_true")
    r = sub.add_parser("role")
    r.add_argument("name")
    r.add_argument("role", choices=ROLES)
    sub.add_parser("remove").add_argument("name")
    sub.add_parser("list")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "add":
            pw = None if args.sso_only else _read_password(args.password_stdin)
            add_user(args.name, pw, args.role, email=args.email)
        elif args.cmd == "passwd":
            set_password(args.name, _read_password(args.password_stdin))
        elif args.cmd == "role":
            set_role(args.name, args.role)
        elif args.cmd == "remove":
            remove_user(args.name)
        else:
            for n, u in sorted(load_users().items()):
                how = "password" if u.get("hash") else "single sign-on only"
                print(f"{n}\t{u['role']}\t{u.get('email', '-')}\t{how}\tcreated {u.get('created', '?')}")
            return
    except (ValueError, KeyError) as e:
        raise SystemExit(f"Not done: {e}") from None
    print("Done. Accounts are in the shared database" if shared.on() else f"Done. Accounts file: {USERS_PATH}")


if __name__ == "__main__":
    main()
