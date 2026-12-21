"""Single sign-on through the organisation's own provider (OpenID Connect), next to accounts.

Works with any OpenID Connect provider, for example Microsoft Entra ID or Google Workspace. It
needs GL_AUTH=accounts, plus an app registered with the provider (that part is yours: an admin
of your Microsoft or Google tenant does it, and it's free on both):

    GL_OIDC_ISSUER         https://login.microsoftonline.com/<tenant id>/v2.0   (Entra ID)
                           https://accounts.google.com                          (Google)
    GL_OIDC_CLIENT_ID      from the app registration
    GL_OIDC_CLIENT_SECRET  from the app registration (keep it out of the repo)
    GL_PUBLIC_URL          the site's address, e.g. https://growth-lens.example.com; register
                           <GL_PUBLIC_URL>/api/auth/sso/callback as the redirect URI
    GL_OIDC_NAME           the button's label, e.g. "Microsoft" (optional)
    GL_OIDC_DOMAINS        e.g. "example.com,example.ca": who may be added on first sign-in (optional)
    GL_OIDC_NEW_ROLE       the role those people get, default viewer (optional)

Who gets in: someone whose verified email matches an account's email (python -m growthlens.auth
add NAME --email them@example.com --sso-only), or, if GL_OIDC_DOMAINS is set, anyone with a
verified email in those domains, who gets an account with GL_OIDC_NEW_ROLE. Everyone else is
refused, even with a valid sign-in at the provider. The session is the same signed cookie as a
password sign-in, so roles and the audit log work the same way.

The flow is the authorization code flow with PKCE, a state value and a nonce, held for ten
minutes in a signed, HttpOnly cookie. The ID token's signature is checked against the provider's
published keys, with its issuer, audience, expiry and nonce.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.parse
import urllib.request

import jwt

from . import auth

STATE_COOKIE = "gl_sso"
STATE_MINUTES = 10
_DISCOVERY: dict = {}
_JWKS: dict = {}


def enabled() -> bool:
    return auth.enabled() and bool(os.getenv("GL_OIDC_ISSUER") and os.getenv("GL_OIDC_CLIENT_ID"))


def label() -> str:
    return os.getenv("GL_OIDC_NAME", "your organisation")


def _issuer() -> str:
    return os.environ["GL_OIDC_ISSUER"].rstrip("/")


def redirect_uri() -> str:
    base = os.getenv("GL_PUBLIC_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("Single sign-on needs GL_PUBLIC_URL, the site's own address")
    return f"{base}/api/auth/sso/callback"


def _get_json(url: str, data: dict | None = None) -> dict:
    """GET, or POST a form. Fixed https hosts from the provider's own discovery document."""
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:          # noqa: S310
        return json.loads(r.read().decode())


def discovery() -> dict:
    iss = _issuer()
    if iss not in _DISCOVERY:
        d = _get_json(f"{iss}/.well-known/openid-configuration")
        if d.get("issuer", "").rstrip("/") != iss:
            raise RuntimeError("The provider's discovery document names another issuer")
        _DISCOVERY[iss] = d
    return _DISCOVERY[iss]


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _sign(payload: dict) -> str:
    body = json.dumps(payload, separators=(",", ":")).encode()
    return f"{_b64(body)}.{_b64(hmac.new(auth.secret(), b'sso|' + body, hashlib.sha256).digest())}"


def _unsign(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    b, s = token.split(".", 1)
    try:
        body = base64.urlsafe_b64decode(b + "=" * (-len(b) % 4))
        sig = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except (ValueError, TypeError):
        return None
    if not hmac.compare_digest(sig, hmac.new(auth.secret(), b"sso|" + body, hashlib.sha256).digest()):
        return None
    d = json.loads(body)
    return d if d.get("exp", 0) >= time.time() else None


def start(next_path: str = "/") -> tuple[str, str]:
    """(the provider's sign-in address, the signed state cookie)."""
    verifier = secrets.token_urlsafe(48)
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    nxt = next_path if next_path.startswith("/") and not next_path.startswith("//") else "/"
    cookie = _sign({"state": state, "nonce": nonce, "verifier": verifier, "next": nxt,
                    "exp": int(time.time() + STATE_MINUTES * 60)})
    q = {"response_type": "code", "client_id": os.environ["GL_OIDC_CLIENT_ID"], "redirect_uri": redirect_uri(),
         "scope": "openid email profile", "state": state, "nonce": nonce,
         "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256"}
    return f"{discovery()['authorization_endpoint']}?{urllib.parse.urlencode(q)}", cookie


def _keys() -> jwt.PyJWKClient:
    uri = discovery()["jwks_uri"]
    if uri not in _JWKS:
        _JWKS[uri] = jwt.PyJWKClient(uri, cache_keys=True)
    return _JWKS[uri]


def finish(code: str, state: str, cookie: str | None) -> dict:
    """Check the answer from the provider and find the account. {"user", "role", "next"};
    raises PermissionError with a message fit to show."""
    st = _unsign(cookie)
    if not st or not hmac.compare_digest(st["state"], state or ""):
        raise PermissionError("The sign-in expired or didn't start here; try again")
    tok = _get_json(discovery()["token_endpoint"], {
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(),
        "client_id": os.environ["GL_OIDC_CLIENT_ID"], "client_secret": os.getenv("GL_OIDC_CLIENT_SECRET", ""),
        "code_verifier": st["verifier"]})
    raw = tok.get("id_token")
    if not raw:
        raise PermissionError("The provider sent no ID token")
    try:
        key = _keys().get_signing_key_from_jwt(raw).key
        claims = jwt.decode(raw, key, algorithms=["RS256", "ES256", "PS256"], audience=os.environ["GL_OIDC_CLIENT_ID"],
                            issuer=discovery()["issuer"], options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    except jwt.PyJWTError as e:
        raise PermissionError(f"The ID token didn't check out ({type(e).__name__})") from None
    if not hmac.compare_digest(str(claims.get("nonce", "")), st["nonce"]):
        raise PermissionError("The ID token doesn't belong to this sign-in")
    who = account_for(identity(claims), claims["sub"])
    return {**who, "next": st["next"]}


def identity(claims: dict) -> str:
    """The address to match accounts on. Entra ID: the sign-in name (UPN), which the tenant
    controls; its email claim can be edited by the user, so it isn't trusted. Others: the email,
    only if the provider says it's verified."""
    if "login.microsoftonline.com" in str(claims.get("iss", "")):
        name = str(claims.get("preferred_username") or "").lower()
    else:
        name = str(claims.get("email") or "").lower() if claims.get("email_verified") is True else ""
    if "@" not in name:
        raise PermissionError("The provider didn't give a verified email or sign-in name")
    return name


def account_for(email: str, subject: str) -> dict:
    """The account with this email; or a new one if its domain is allowed; else PermissionError.
    An account is tied to the provider's user ID (sub) at its first sign-in, and must match it after."""
    for name, u in auth.load_users().items():
        if u.get("email", "").lower() == email:
            if u.get("sso_sub") and not hmac.compare_digest(u["sso_sub"], subject):
                raise PermissionError("This account is tied to another sign-in at the provider; ask an admin")
            if not u.get("sso_sub"):
                auth.bind_sso(name, subject)
            return {"user": name, "role": u["role"]}
    domains = {d.strip().lower() for d in os.getenv("GL_OIDC_DOMAINS", "").split(",") if d.strip()}
    if email.rsplit("@", 1)[-1] in domains:
        name = re.sub(r"[^a-z0-9._-]", "-", email.split("@")[0])[:40].strip("-.") or "user"
        base, n, users = name, 2, auth.load_users()
        while name in users:
            name, n = f"{base}{n}", n + 1
        role = os.getenv("GL_OIDC_NEW_ROLE", "viewer")
        auth.add_user(name, None, role, email=email)
        auth.bind_sso(name, subject)
        return {"user": name, "role": role, "created": True}
    raise PermissionError(f"{email} has no Growth Lens account; ask an admin to add it")
