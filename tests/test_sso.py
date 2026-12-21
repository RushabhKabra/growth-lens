"""Single sign-on (growthlens/sso.py) against a fake OpenID Connect provider: the good path, and
each way a sign-in must be refused."""
import time
import urllib.parse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

import api.main as main
from growthlens import audit, auth, sso

ISS, CLIENT, SITE = "https://idp.example.test", "growth-lens-app", "https://lens.example.test"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Provider:
    """Answers discovery and the token endpoint; `claims` is what the next ID token says."""

    def __init__(self):
        self.claims, self.key, self.last_token_request = {}, KEY, None

    def get_json(self, url, data=None):
        if url.endswith("/.well-known/openid-configuration"):
            return {"issuer": ISS, "authorization_endpoint": f"{ISS}/authorize", "token_endpoint": f"{ISS}/token",
                    "jwks_uri": f"{ISS}/keys"}
        assert url == f"{ISS}/token"
        self.last_token_request = data
        now = int(time.time())
        body = {"iss": ISS, "aud": CLIENT, "sub": "user-123", "iat": now, "exp": now + 300, **self.claims}
        return {"id_token": jwt.encode(body, self.key, algorithm="RS256", headers={"kid": "k1"})}


class Keys:
    def get_signing_key_from_jwt(self, _token):
        return type("K", (), {"key": KEY.public_key()})()


@pytest.fixture
def idp(monkeypatch, tmp_path):
    for k, v in {"GL_AUTH": "accounts", "GL_SESSION_SECRET": "s" * 40, "GL_OIDC_ISSUER": ISS,
                 "GL_OIDC_CLIENT_ID": CLIENT, "GL_OIDC_CLIENT_SECRET": "shh", "GL_PUBLIC_URL": SITE,
                 "GL_OIDC_NAME": "Example"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("GL_OIDC_DOMAINS", raising=False)
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    monkeypatch.setattr(auth, "_FAILS", {})
    monkeypatch.setattr(sso, "_DISCOVERY", {})
    p = Provider()
    monkeypatch.setattr(sso, "_get_json", p.get_json)
    monkeypatch.setattr(sso, "_keys", lambda: Keys())
    auth.add_user("priya", None, "analyst", email="priya@example.com")
    return p


def sign_in(idp, claims, next_path="/promotions", tamper=None):
    c = TestClient(main.app, follow_redirects=False)
    r = c.get("/api/auth/sso/start", params={"next": next_path})
    assert r.status_code == 302
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r.headers["location"]).query))
    idp.claims = {"nonce": q["nonce"], **claims}
    state = q["state"] if tamper != "state" else "not-the-state"
    back = c.get("/api/auth/sso/callback", params={"code": "abc", "state": state})
    return c, q, back


def test_login_page_offers_the_provider(idp):
    me = TestClient(main.app).get("/api/auth/me").json()
    assert me["sso"] == {"label": "Example"}


def test_start_uses_pkce_state_and_nonce(idp):
    _, q, _ = sign_in(idp, {"email": "priya@example.com", "email_verified": True})
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) >= 43
    assert q["redirect_uri"] == f"{SITE}/api/auth/sso/callback" and q["client_id"] == CLIENT
    assert "code_verifier" in idp.last_token_request and idp.last_token_request["client_secret"] == "shh"


def test_good_sign_in_opens_a_session_for_the_matching_account(idp):
    c, _, back = sign_in(idp, {"email": "priya@example.com", "email_verified": True})
    assert back.status_code == 302 and back.headers["location"] == f"{SITE}/promotions"
    assert c.get("/api/auth/me").json()["user"] == "priya"
    assert c.post("/api/powerbi").status_code == 200                       # analyst role carried over
    assert auth.load_users()["priya"]["sso_sub"] == "user-123"            # tied to the provider's user ID
    assert any(e["action"] == "signed_in" and e["actor"] == "priya" and e.get("via") == "single sign-on"
               for e in audit.recent(5))


@pytest.mark.parametrize("case", ["state", "nonce", "signature", "audience", "unverified", "stranger", "subject"])
def test_each_bad_sign_in_is_refused(idp, case):
    claims = {"email": "priya@example.com", "email_verified": True}
    if case == "subject":                                                   # someone else at the provider, same address
        auth.bind_sso("priya", "someone-else")
    if case == "nonce":
        claims["nonce"] = "replayed"
    if case == "signature":
        idp.key = OTHER_KEY
    if case == "audience":
        claims["aud"] = "another-app"
    if case == "unverified":
        claims["email_verified"] = False
    if case == "stranger":
        claims["email"] = "eve@elsewhere.test"
    c, _, back = sign_in(idp, claims, tamper=case)
    assert back.status_code == 302 and back.headers["location"].startswith(f"{SITE}/login?error=")
    assert c.get("/api/auth/me").json()["user"] is None
    assert audit.recent(1)[0]["action"] == "sign_in_failed"


def test_entra_matches_the_sign_in_name_not_the_editable_email(idp, monkeypatch):
    ms = "https://login.microsoftonline.com/tenant-id/v2.0"
    claims = {"iss": ms, "preferred_username": "priya@example.com", "email": "ceo@example.com"}
    assert sso.identity(claims) == "priya@example.com"
    assert sso.identity({"iss": ISS, "email": "x@example.com", "email_verified": True}) == "x@example.com"
    with pytest.raises(PermissionError):
        sso.identity({"iss": ISS, "email": "x@example.com"})              # no verified flag: not trusted


def test_allowed_domains_get_a_new_viewer_account(idp, monkeypatch):
    monkeypatch.setenv("GL_OIDC_DOMAINS", "example.com")
    c, _, back = sign_in(idp, {"email": "sam.lee@example.com", "email_verified": True})
    assert back.headers["location"] == f"{SITE}/promotions"
    u = auth.load_users()["sam.lee"]
    assert u["role"] == "viewer" and u["email"] == "sam.lee@example.com" and u["hash"] == ""


def test_single_sign_on_only_accounts_have_no_password(idp):
    r = TestClient(main.app).post("/api/auth/login", json={"username": "priya", "password": "anything at all"})
    assert r.status_code == 401


def test_next_cannot_send_people_to_another_site(idp):
    _, _, back = sign_in(idp, {"email": "priya@example.com", "email_verified": True}, next_path="//evil.test/x")
    assert back.headers["location"] == f"{SITE}/"
