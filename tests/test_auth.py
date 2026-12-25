"""Per-person sign-in (GL_AUTH=accounts): accounts, roles, sessions, lockout and the audit trail."""
import json
import time

import pytest
from fastapi.testclient import TestClient

import api.main as main
from growthlens import audit, auth

PW = "correct horse battery"


@pytest.fixture
def accounts(monkeypatch, tmp_path):
    monkeypatch.setenv("GL_AUTH", "accounts")
    monkeypatch.setenv("GL_SESSION_SECRET", "x" * 40)
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    monkeypatch.setattr(auth, "_FAILS", {})
    for name, role in (("vera", "viewer"), ("ana", "analyst"), ("adam", "admin")):
        auth.add_user(name, PW, role)
    return TestClient(main.app)


def sign_in(c, name, pw=PW):
    return c.post("/api/auth/login", json={"username": name, "password": pw})


def test_off_by_default_keeps_local_use_open(monkeypatch):
    monkeypatch.delenv("GL_AUTH", raising=False)
    c = TestClient(main.app)
    assert c.get("/api/overview").status_code == 200
    assert c.get("/api/auth/me").json() == {"mode": "off", "user": None, "role": None, "sso": None}
    assert c.post("/api/auth/login", json={"username": "a", "password": "b"}).status_code == 404


def test_passwords_are_hashed_with_their_own_salt(accounts):
    users = json.loads(auth.USERS_PATH.read_text())
    assert all(PW not in json.dumps(u) for u in users.values())
    hashes = [u["hash"] for u in users.values()]
    assert len(set(hashes)) == 3 and all(h.startswith("scrypt$") for h in hashes)


def test_rules_for_new_accounts(accounts):
    with pytest.raises(ValueError):
        auth.add_user("short", "five5", "viewer")                    # under six characters
    with pytest.raises(ValueError):
        auth.add_user("Bad Name", PW, "viewer")
    with pytest.raises(ValueError):
        auth.add_user("vera", PW, "viewer")                      # already exists
    with pytest.raises(ValueError):
        auth.add_user("newbie", PW, "owner")                     # no such role


def test_pages_need_a_session_and_the_session_is_httponly(accounts):
    c = accounts
    assert c.get("/api/overview").status_code == 401
    assert c.get("/api/health").status_code == 200
    r = sign_in(c, "vera")
    assert r.status_code == 200 and r.json() == {"user": "vera", "role": "viewer"}
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and PW not in cookie
    assert c.get("/api/overview").status_code == 200
    assert c.get("/api/auth/me").json()["user"] == "vera"


def test_wrong_password_and_unknown_user_look_the_same(accounts):
    a, b = sign_in(accounts, "vera", "wrong password!!"), sign_in(accounts, "nobody", PW)
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_roles_decide_what_each_person_can_do(accounts):
    c = accounts
    sign_in(c, "vera")
    assert c.post("/api/powerbi").status_code == 403             # viewers read, they don't run things
    assert c.post("/api/ask", json={"question": "share by brand"}).status_code == 200
    assert c.get("/api/audit").status_code == 403
    sign_in(c, "ana")
    assert c.post("/api/powerbi").status_code == 200
    assert c.get("/api/audit").status_code == 403
    sign_in(c, "adam")
    assert c.get("/api/audit").status_code == 200


def test_actions_are_logged_under_the_signed_in_name_not_a_header(accounts):
    c = accounts
    sign_in(c, "ana")
    c.post("/api/powerbi", headers={"x-gl-user": "someone-else"})
    last = audit.recent(1)[0]
    assert last["action"] == "powerbi_export" and last["actor"] == "ana"


def test_a_forged_or_expired_session_is_refused(accounts):
    token = auth.make_session("vera")
    body, sig = token.split(".")
    forged = auth.make_session("vera").replace(body, body[:-2] + ("A" if body[-2] != "A" else "B") + body[-1])
    assert auth.read_session(forged) is None
    assert auth.read_session(token, now=time.time() + auth.SESSION_HOURS * 3600 + 5) is None
    c = accounts
    c.cookies.set(auth.COOKIE, forged)
    assert c.get("/api/overview").status_code == 401


def test_role_change_removal_and_new_password_take_effect_at_once(accounts):
    c = accounts
    sign_in(c, "ana")
    auth.set_role("ana", "viewer")
    assert c.post("/api/powerbi").status_code == 403
    auth.set_password("ana", PW + "!")                           # signs her out everywhere
    assert c.get("/api/overview").status_code == 401
    sign_in(c, "vera")
    auth.remove_user("vera")
    assert c.get("/api/overview").status_code == 401


def test_too_many_failed_sign_ins_lock_the_name(accounts):
    for _ in range(auth.MAX_FAILS):
        assert sign_in(accounts, "vera", "not the password").status_code == 401
    assert sign_in(accounts, "vera").status_code == 429          # even the right password waits
    assert audit.recent(1)[0]["action"] == "sign_in_failed"
    assert PW not in json.dumps(audit.recent(10))


def test_sign_out_clears_the_cookie(accounts):
    c = accounts
    sign_in(c, "vera")
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/overview").status_code == 401


def test_accounts_mode_needs_a_long_secret(monkeypatch):
    monkeypatch.setenv("GL_AUTH", "accounts")
    monkeypatch.setenv("GL_SESSION_SECRET", "short")
    with pytest.raises(RuntimeError):
        auth.secret()
