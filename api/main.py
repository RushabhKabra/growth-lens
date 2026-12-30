"""Growth Lens API (FastAPI). Thin layer: every endpoint calls growthlens.* and returns JSON.

Run:  uvicorn api.main:app --reload --port 8000
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import time
import urllib.parse
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from api import answers
from growthlens import (
    askfile,
    assortment,
    alerts,
    analytics,
    anydata,
    anyview,
    attributes,
    audit,
    availability,
    auth,
    company,
    config,
    db,
    deck,
    filereport,
    forecast,
    filecheck,
    loads,
    mapping,
    nlq,
    pipeline,
    planner,
    powerbi,
    prebuild,
    report,
    shared,
    shelf,
    snapshots,
    sso,
    stores,
    watch,
)


def _check_public_demo() -> None:
    """On a public address, a missing setting must stop the app, not leave it open."""
    problems = [text for wrong, text in (
        (not auth.enabled(), "GL_AUTH must be 'accounts', so people have to sign in"),
        (len(API_KEY) < 24, "GL_API_KEY must be set, to 24 characters or more"),
        (shared.on(), "GL_STATE_URL must be empty: the demo keeps its answers in one server's memory"),
        (not config.IS_DEMO, "a real company's data can't be served as the public demo"),
    ) if wrong]
    if problems:
        raise RuntimeError("Not starting. GL_PUBLIC_DEMO is on, and " + "; ".join(problems) + ". See docs/FREE_HOSTING.md")


@asynccontextmanager
async def lifespan(_app):
    if config.PUBLIC_DEMO:
        _check_public_demo()
        answers.SAVED.update(prebuild.load_answers())
    if auth.enabled():
        auth.secret()                 # fail at start, not at the first sign-in, if the secret is missing
    if not config.DB_PATH.exists() and company.ready():   # first start: build the model from the files
        pipeline.run(if_needed=True)
    if not prebuild.load() and os.getenv("GL_WARM", "1") == "1" and config.DB_PATH.exists():  # fill the model caches in the background (planner: ~15 s cold)
        import threading
        threading.Thread(target=planner.plan, daemon=True).start()
    # The public demo keeps the database open: opening the file each time is a quarter of a report's work.
    kept = db.connect(read_only=True) if config.PUBLIC_DEMO and config.DB_PATH.exists() else None
    yield
    if kept:
        kept.close()


app = FastAPI(title="Growth Lens API", version="0.4.0", lifespan=lifespan,
              **({"docs_url": None, "redoc_url": None, "openapi_url": None} if config.PUBLIC_DEMO else {}),
              description=f"{company.label()} All endpoints are read-only except the pipeline, "
                          "report and export runners.")

PENDING = config.DATA_DIR / "pending"
API_KEY = os.getenv("GL_API_KEY", "")                       # empty = local use, no key needed
MAX_UPLOAD_BYTES = int(float(os.getenv("GL_MAX_UPLOAD_MB", "25")) * 1024 * 1024)
PENDING_TTL_SECONDS = 3600


def bad(e: ValueError) -> HTTPException:
    """409 when the page only lacks a file (the web app shows that as a note), 400 for a bad request."""
    return HTTPException(409 if isinstance(e, company.NeedsData) else 400, str(e))


@app.exception_handler(company.NeedsData)
async def needs_data(_request: Request, e: company.NeedsData):
    return JSONResponse({"detail": str(e)}, status_code=409)


@app.exception_handler(snapshots.Held)
async def held(_request: Request, e: snapshots.Held):
    """Built but not live. `approvable` lets the page offer to publish it anyway, with a note."""
    return JSONResponse({"detail": loads.HELD.format(e),
                         "approvable": True}, status_code=422)


@app.exception_handler(loads.AlreadyRunning)
async def already_running(_request: Request, e: loads.AlreadyRunning):
    return JSONResponse({"detail": str(e)}, status_code=423)


@app.exception_handler(anydata.CantRead)
async def cant_read(_request: Request, e: anydata.CantRead):
    return JSONResponse({"detail": str(e)}, status_code=404 if "no such dataset" in str(e) else 400)


@app.exception_handler(FileNotFoundError)
@app.exception_handler(duckdb.IOException)
async def dataset_gone(request: Request, e: Exception):
    """A dataset removed while it was being read. Left unhandled, the server also drops the connection, and with it the
    next request on it."""
    if not request.url.path.startswith("/api/datasets") or (isinstance(e, duckdb.IOException) and "No files found" not in str(e)):
        raise e
    logging.getLogger("uvicorn.error").warning("Dataset files missing: %s", e)
    return JSONResponse({"detail": "This dataset's files are no longer there. It may have just been removed"}, status_code=404)


def cant_reach(e: shared.Unavailable) -> JSONResponse:
    return JSONResponse({"detail": str(e)}, status_code=503)


@app.exception_handler(shared.Unavailable)
async def shared_unavailable(_request: Request, e: shared.Unavailable):
    return cant_reach(e)


# What still answers before any data is loaded: signing in, and the pages that load it.
NO_MODEL_NEEDED = ("/api/health", "/api/ready", "/api/auth/", "/api/hub/", "/api/filters", "/api/audit", "/api/pipeline/run", "/api/loads/", "/api/datasets")


@app.middleware("http")
async def saved_answers(request: Request, call_next):        # first here, so it runs inside all the checks below
    return await (answers.serve(request, call_next) if config.PUBLIC_DEMO else call_next(request))


# The public demo takes no files, so nobody can put a real retailer's data on it. A rebuild would also undo the
# prebuilt models, and take minutes on a free server.
OFF_IN_PUBLIC_DEMO = ("/api/hub/preview", "/api/hub/check", "/api/hub/commit", "/api/pipeline/run", "/api/versions/use", "/api/loads/approve",
                      "/api/datasets/look", "/api/datasets/add", "/api/datasets/remove", "/api/datasets/brands",
                      "/api/datasets/more/look", "/api/datasets/more", "/api/datasets/undo")


@app.middleware("http")
async def no_files_in_public_demo(request: Request, call_next):
    if config.PUBLIC_DEMO and request.url.path.rstrip("/") in OFF_IN_PUBLIC_DEMO:
        return JSONResponse({"detail": "Loading files is switched off in the online demo"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def require_model(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api") and not path.startswith(NO_MODEL_NEEDED) and not config.DB_PATH.exists():
        return JSONResponse({"detail": "No data is loaded yet. Start on Sources and mapping"}, status_code=409)
    return await call_next(request)


@app.middleware("http")
async def require_api_key(request: Request, call_next):
    """If GL_API_KEY is set, every /api route except /api/health and /api/ready needs the X-API-Key header.
    The Next.js server adds it for the browser (web/proxy.ts), so the key never reaches the page."""
    if API_KEY and request.url.path.startswith("/api") and request.url.path not in ("/api/health", "/api/ready"):
        sent = request.headers.get("x-api-key", "")
        if not hmac.compare_digest(sent, API_KEY):
            return JSONResponse({"detail": "Missing or wrong API key"}, status_code=401)
    return await call_next(request)


# With GL_AUTH=accounts: which role each route needs. Every other /api route needs "viewer".
OPEN_PATHS = {"/api/health", "/api/ready", "/api/auth/login", "/api/auth/logout", "/api/auth/me",
              "/api/auth/sso/start", "/api/auth/sso/callback"}
ROLE_NEEDED = {"/api/quality/ack": "analyst", "/api/alerts/ack": "analyst","/api/pipeline/run": "analyst", "/api/report": "analyst", "/api/deck": "analyst",
               "/api/attributes/create": "analyst", "/api/attributes/assign": "analyst", "/api/attributes/delete": "analyst",
               "/api/powerbi": "analyst", "/api/hub/preview": "analyst", "/api/hub/check": "analyst",
               "/api/hub/commit": "analyst",
               "/api/datasets/look": "analyst", "/api/datasets/add": "analyst", "/api/datasets/remove": "analyst", "/api/datasets/brands": "analyst",
               "/api/datasets/more/look": "analyst", "/api/datasets/more": "analyst", "/api/datasets/undo": "analyst",
               "/api/versions/use": "analyst", "/api/loads/approve": "analyst", "/api/loads/dismiss": "analyst", "/api/audit": "admin"}


@app.middleware("http")
async def require_session(request: Request, call_next):
    """With GL_AUTH=accounts, every /api route but the open ones needs a valid session cookie and a
    role high enough for the route (growthlens/auth.py). Off by default."""
    request.state.user = request.state.role = None
    path = request.url.path
    if auth.enabled() and path.startswith("/api") and path not in OPEN_PATHS:
        try:
            who = await run_in_threadpool(auth.read_session, request.cookies.get(auth.COOKIE))
        except shared.Unavailable as e:
            return cant_reach(e)
        if not who:
            return JSONResponse({"detail": "Sign in required"}, status_code=401)
        if not auth.allows(who["role"], ROLE_NEEDED.get(path, "viewer")):
            return JSONResponse({"detail": f"Your role ({who['role']}) can't do this; ask an admin"}, status_code=403)
        request.state.user, request.state.role = who["user"], who["role"]
    return await call_next(request)


@app.middleware("http")
async def one_model_per_request(request: Request, call_next):        # last here, so it runs around everything above
    """A page reads one version of the model from start to end, even if a new one goes live halfway."""
    if not request.url.path.startswith("/api") or request.url.path in ("/api/health", "/api/ready"):
        return await call_next(request)
    path = await run_in_threadpool(db.current)
    with db.pinned(path):
        if path:
            await run_in_threadpool(prebuild.load_once)
        return await call_next(request)


def actor(request: Request) -> str:
    """Who did it: the signed-in account; without accounts, the user the web server signed in
    (X-GL-User, from basic auth), else the client address."""
    if auth.enabled():
        return getattr(request.state, "user", None) or "unknown"
    return request.headers.get("x-gl-user") or (request.client.host if request.client else "unknown")


class Login(BaseModel):
    username: str
    password: str


def visitor(request: Request) -> str:
    """The visitor's address. Behind the web server every request comes from the web server's own address, so it
    passes the visitor's on (web/proxy.ts). Believed only with an API key: without one, anyone could send it."""
    passed_on = request.headers.get("x-gl-client", "")[:64] if API_KEY else ""
    return passed_on or (request.client.host if request.client else "")


def _secure_cookie(request: Request) -> bool:
    flag = os.getenv("GL_COOKIE_SECURE", "auto").lower()
    if flag in ("1", "true", "yes"):
        return True
    if flag in ("0", "false", "no"):
        return False
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


@app.post("/api/auth/login")
def login(body: Login, request: Request):
    if not auth.enabled():
        raise HTTPException(404, "Sign-in is off (GL_AUTH is not 'accounts')")
    r = auth.check_password(body.username, body.password, visitor(request))
    if not r["ok"]:
        audit.log("sign_in_failed", (body.username or "")[:40].lower(), reason=r["reason"])
        if r["reason"] == "locked":
            raise HTTPException(429, "Too many failed sign-ins; try again in 15 minutes")
        raise HTTPException(401, "Wrong user name or password")
    audit.log("signed_in", r["user"])
    resp = JSONResponse({"user": r["user"], "role": r["role"]})
    resp.set_cookie(auth.COOKIE, auth.make_session(r["user"]), max_age=auth.SESSION_HOURS * 3600,
                    httponly=True, samesite="lax", secure=_secure_cookie(request), path="/")
    return resp


@app.post("/api/auth/logout")
def logout(request: Request):
    who = auth.read_session(request.cookies.get(auth.COOKIE)) if auth.enabled() else None
    if who:
        audit.log("signed_out", who["user"])
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE, path="/")
    return resp


@app.get("/api/auth/me")
def me(request: Request):
    if not auth.enabled():
        return {"mode": auth.mode(), "user": None, "role": None, "sso": None}
    who = auth.read_session(request.cookies.get(auth.COOKIE))
    return {"mode": "accounts", "user": who and who["user"], "role": who and who["role"],
            "sso": {"label": sso.label()} if sso.enabled() else None}


@app.get("/api/auth/sso/start")
def sso_start(request: Request, next: str = "/"):
    """Send the browser to the organisation's sign-in page (growthlens/sso.py)."""
    if not sso.enabled():
        raise HTTPException(404, "Single sign-on isn't set up")
    url, state = sso.start(next)
    resp = RedirectResponse(url, status_code=302)
    resp.set_cookie(sso.STATE_COOKIE, state, max_age=sso.STATE_MINUTES * 60, httponly=True, samesite="lax",
                    secure=_secure_cookie(request), path="/api/auth/sso")
    return resp


@app.get("/api/auth/sso/callback")
def sso_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if not sso.enabled():
        raise HTTPException(404, "Single sign-on isn't set up")
    base = os.getenv("GL_PUBLIC_URL", "").rstrip("/")
    try:
        if error:
            raise PermissionError(f"The provider said: {error[:80]}")
        who = sso.finish(code, state, request.cookies.get(sso.STATE_COOKIE))
    except PermissionError as e:
        audit.log("sign_in_failed", "single sign-on", reason=str(e)[:200])
        resp = RedirectResponse(f"{base}/login?error={urllib.parse.quote(str(e))}", status_code=302)
    else:
        audit.log("signed_in", who["user"], via="single sign-on", **({"account_created": True} if who.get("created") else {}))
        resp = RedirectResponse(f"{base}{who['next']}", status_code=302)
        resp.set_cookie(auth.COOKIE, auth.make_session(who["user"]), max_age=auth.SESSION_HOURS * 3600,
                        httponly=True, samesite="lax", secure=_secure_cookie(request), path="/")
    resp.delete_cookie(sso.STATE_COOKIE, path="/api/auth/sso")
    return resp


@app.get("/api/health")
async def health():                    # async: answers at once, however busy the rest is
    return {"ok": True, "db": config.DB_PATH.exists(), "label": company.label()}


@app.get("/api/ready")
def ready():
    """For a monitor: 200 with the age of the numbers and whether the Monday report is late, 503 if pages can't work."""
    r = watch.ready()
    return JSONResponse(r, status_code=200 if r["ready"] else 503)


@app.get("/api/filters")
def filters():
    if not config.DB_PATH.exists():        # a new company folder: enough for the pages to say so
        return {k: [] for k in ("brands", "our_brands", "segments", "our_segments", "banners", "markets", "regions",
                                "attributes")} | {"latest_week": None, "company": {
            "name": company.settings()["name"], "demo": config.IS_DEMO, "label": company.label(), "empty": True}}
    return analytics.filters()


@app.get("/api/overview")
def overview():
    return analytics.overview()


@app.get("/api/sales")
def sales(dim: str = "brand", scope: str = "ours", brand: str = "All", attr: str = "All"):
    if dim not in ("brand", "banner", "region", "segment", "product", "attribute"):
        raise HTTPException(400, "dim must be brand, banner, region, segment, product or attribute")
    try:
        return analytics.sales(dim, scope, brand, attr)
    except ValueError as e:
        raise bad(e)


@app.get("/api/share")
def share(segment: str = "All", region: str = "All", attr: str = "All"):
    try:
        return analytics.share(segment, region, attr)
    except ValueError as e:
        raise bad(e)


# ------------------------------------------------------------------ product attributes (tags)
class TagCreate(BaseModel):
    name: str
    description: str = ""


class TagAssign(BaseModel):
    name: str
    upcs: list[str]
    on: bool = True


class TagDelete(BaseModel):
    name: str


@app.get("/api/attributes")
def product_attributes():
    """The team's own product tags and which products carry each."""
    return attributes.overview()


@app.post("/api/attributes/create")
def product_attribute_create(body: TagCreate, request: Request):
    try:
        a = attributes.create(body.name, body.description, actor(request))
    except ValueError as e:
        raise bad(e)
    audit.log("tag_created", actor(request), tag=a["name"])
    return attributes.overview()


@app.post("/api/attributes/assign")
def product_attribute_assign(body: TagAssign, request: Request):
    if len(body.upcs) > 500:
        raise HTTPException(400, "Too many products in one change")
    try:
        a = attributes.assign(body.name, body.upcs, body.on, actor(request))
    except ValueError as e:
        raise bad(e)
    audit.log("tag_added" if body.on else "tag_removed", actor(request), tag=a["name"], upcs=body.upcs[:50])
    return attributes.overview()


@app.post("/api/attributes/delete")
def product_attribute_delete(body: TagDelete, request: Request):
    try:
        attributes.delete(body.name, actor(request))
    except ValueError as e:
        raise bad(e)
    audit.log("tag_deleted", actor(request), tag=body.name)
    return attributes.overview()


@app.get("/api/pricing")
def pricing(brand: str | None = None, segment: str | None = None):
    return analytics.pricing(brand, segment)


def _overrides(funded_pct, gross_margin_pct, retailer_margin_pct, promo_fixed_fee) -> dict:
    return {"trade_funded_pct": funded_pct, "gross_margin_pct": gross_margin_pct,
            "retailer_margin_pct": retailer_margin_pct, "promo_fixed_fee": promo_fixed_fee}


@app.get("/api/promotions")
def promotions(brand: str | None = None, segment: str | None = None, market: str | None = None,
               funded_pct: float | None = None, gross_margin_pct: float | None = None,
               retailer_margin_pct: float | None = None, promo_fixed_fee: float | None = None,
               seasonal: bool = True):
    company.need("promotions", "Promotion performance")
    try:
        return analytics.promotions(brand, segment, market,
                                    _overrides(funded_pct, gross_margin_pct, retailer_margin_pct, promo_fixed_fee),
                                    seasonal_on=seasonal)
    except ValueError as e:
        raise bad(e)


@app.get("/api/trade-spend")
def trade_spend(funded_pct: float | None = None, gross_margin_pct: float | None = None,
                retailer_margin_pct: float | None = None, promo_fixed_fee: float | None = None, attr: str = "All"):
    """Portfolio trade-spend P&L (latest 52 weeks) under default or what-if assumptions, optionally for one product tag."""
    company.need("promotions", "Trade spend")
    try:
        out = analytics.promo_portfolio(52, _overrides(funded_pct, gross_margin_pct, retailer_margin_pct, promo_fixed_fee), attr)
    except ValueError as e:
        raise bad(e)
    return {k: out[k] for k in ("summary", "pnl", "assumptions", "defaults", "attr")}


@app.get("/api/plan")
def promo_plan(year: int | None = None, funded_pct: float | None = None, gross_margin_pct: float | None = None,
               retailer_margin_pct: float | None = None, promo_fixed_fee: float | None = None):
    """Next year's best promotion events, where both we and the retailer come out ahead."""
    company.need("promotions", "The promotion planner")
    first = company.profile()["next_year"]
    if year is not None and not first <= year <= 2035:
        raise HTTPException(400, f"year must be {first}-2035")
    try:
        return planner.plan(year, _overrides(funded_pct, gross_margin_pct, retailer_margin_pct, promo_fixed_fee))
    except ValueError as e:
        raise bad(e)


@app.get("/api/promotions/portfolio")
def promotions_portfolio():
    company.need("promotions", "The promotion summary")
    return analytics.promo_portfolio(52)["summary"]


@app.get("/api/calendar")
def planning_calendar(region: str | None = None, year: int | None = None):
    from growthlens import calendar as cal
    if (region and region not in cal.REGION_SUBDIV) or (year is not None and not 2024 <= year <= 2035):
        raise HTTPException(400, "region must be one of Ontario, Quebec, West, Atlantic; year 2024-2035")
    return analytics.planning_calendar(region, year)


@app.get("/api/weather")
def weather_view(segment: str | None = None):
    if segment and segment not in analytics._our_segments():
        raise HTTPException(400, "unknown segment")
    return analytics.weather_view(segment=segment)


@app.get("/api/drivers")
def drivers(segment: str | None = None):
    if segment and segment not in analytics._our_segments():
        raise HTTPException(400, "unknown segment")
    return analytics.drivers(segment)


@app.get("/api/talking-points")
def talking_points():
    return analytics.talking_points()


PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@app.get("/api/deck")
def buyer_deck(banner: str, request: Request):
    """A 9-slide buyer deck for one retailer (.pptx, opens in Keynote and PowerPoint).
    Buyer-safe numbers only: no margins, promotion ROI or funding of ours."""
    if banner not in deck.banners():
        raise HTTPException(400, f"Unknown retailer; choose one of {', '.join(deck.banners())}")
    path = deck.build(banner)
    audit.log("buyer_deck_built", actor(request), banner=banner, file=path.name)
    return FileResponse(path, media_type=PPTX, filename=path.name)


@app.get("/api/premium")
def premium():
    return analytics.premium()


@app.get("/api/quality")
def quality():
    return analytics.quality()


class Ack(BaseModel):
    issue_key: str
    owner: str
    note: str = ""


@app.post("/api/quality/ack")
def quality_ack(body: Ack, request: Request):
    from growthlens import register
    try:
        out = register.acknowledge(body.issue_key, body.owner, body.note)
        audit.log("issue_acknowledged", actor(request), issue_key=body.issue_key, owner=out["owner"])
        return out
    except KeyError:
        raise HTTPException(404, "Unknown issue")
    except ValueError as e:
        raise bad(e)


@app.get("/api/alerts")
def kpi_alerts():
    """KPI alerts (growthlens/alerts.py): rules from config/alert_rules.json checked against the model."""
    try:
        return alerts.evaluate()
    except ValueError as e:  # a bad rule in config/alert_rules.json
        raise HTTPException(500, f"Alert rules: {e}")


@app.get("/api/scorecard")
def scorecard(by: str = "banner", weeks: int = 4):
    """Our sales, category sales, share change and price index for each retailer (or segment, region, total)
    over the latest `weeks` against the same weeks a year ago. Same numbers the alert rules check."""
    if by not in ("banner", "segment", "region", "total"):
        raise HTTPException(400, "by must be banner, segment, region or total")
    if not 1 <= weeks <= 52:
        raise HTTPException(400, "weeks must be between 1 and 52")
    df = alerts.sales_metrics(by, weeks)
    return {"by": by, "weeks": weeks, "rows": json.loads(df.to_json(orient="records", date_format="iso"))}


@app.get("/api/availability")
def out_of_stocks(banner: str = "All", attr: str = "All"):
    """Possible out-of-stocks from store POS: out now, lost sales, repeat problems, every outage."""
    try:
        return availability.view(banner, attr)
    except ValueError as e:
        raise bad(e)


@app.get("/api/stores")
def store_scorecard(banner: str = "All", region: str = "All"):
    """Every store of the retailers that send store POS: sales, size index, items, out-of-stocks."""
    try:
        return stores.scorecard(banner, region)
    except ValueError as e:
        raise bad(e)


@app.get("/api/stores/{store}")
def store_detail(store: str):
    """One store: why it does as it does, weekly trend, items and listing gaps, out-of-stocks."""
    try:
        return stores.detail(store)
    except ValueError as e:
        raise HTTPException(404 if e.args and str(e.args[0]).startswith("Unknown store") else 400, str(e))


@app.get("/api/forecast")
def sales_forecast(scope: str = "ours", by: str = "total", attr: str = "All"):
    """13-week sales forecast with ranges and a backtest, for our brands or the category,
    in total or by retailer, region or segment, optionally for one product tag."""
    try:
        return forecast.forecast(scope, by, attr=attr)
    except ValueError as e:
        raise bad(e)


class AlertAck(BaseModel):
    alert_key: str
    owner: str
    note: str = ""


@app.post("/api/alerts/ack")
def kpi_alert_ack(body: AlertAck, request: Request):
    try:
        out = alerts.acknowledge(body.alert_key, body.owner, body.note)
        audit.log("alert_acknowledged", actor(request), alert_key=body.alert_key, owner=out["owner"])
        return out
    except KeyError:
        raise HTTPException(404, "Unknown alert")
    except ValueError as e:
        raise bad(e)


@app.get("/api/quality/stream")
def quality_stream(banner: str, region: str):
    return analytics.recon_stream(banner, region)


@app.get("/api/sql/{name}")
def sql_source(name: str):
    """The SQL behind a screen, so reviewers can read it. Only files in sql/ are served."""
    candidates = [config.SQL_DIR / "analytics" / f"{name}.sql", config.SQL_DIR / f"{name}.sql"]
    path = next((p for p in candidates if p.is_file() and p.resolve().is_relative_to(config.SQL_DIR.resolve())), None)
    if path is None:
        raise HTTPException(404, "No such SQL file")
    return {"name": name, "path": str(path.relative_to(config.ROOT)), "sql": path.read_text()}


class Publish(BaseModel):
    approve_note: str = ""     # why numbers that look wrong are right (growthlens/snapshots.py)
    background: bool = False   # answer 202 at once; GET /api/loads/current then says how far it is (growthlens/loads.py)


@app.post("/api/pipeline/run")
def run_pipeline(request: Request, body: Publish | None = None):
    body = body or Publish()
    job = {"kind": "rebuild", "who": actor(request), "note": body.approve_note}
    if body.background:
        return JSONResponse(loads.start(**job), status_code=202)
    try:
        return loads.perform(job)
    except snapshots.Held:
        raise
    except ValueError as e:
        raise bad(e)


@app.get("/api/loads/current")
def current_load():
    """The load that is running, or the last one: its step, and why it was held or failed. Null if there is none."""
    return loads.current()


class HeldLoad(BaseModel):
    id: str
    note: str = ""


@app.post("/api/loads/approve", status_code=202)
def approve_load(body: HeldLoad, request: Request):
    """Publish a held load after all. Runs in the background too."""
    try:
        return loads.approve(body.id, body.note, actor(request))
    except KeyError:
        raise HTTPException(404, "That load is no longer waiting. Load the file again")
    except loads.AlreadyRunning:
        raise
    except ValueError as e:
        raise bad(e)


@app.post("/api/loads/dismiss")
def dismiss_load(body: HeldLoad):
    loads.dismiss(body.id)
    return {"ok": True}


@app.get("/api/versions")
def versions():
    return snapshots.listing()


class UseVersion(BaseModel):
    id: str
    note: str


@app.post("/api/versions/use")
def use_version(body: UseVersion, request: Request):
    """Go back to a kept version. Files loaded after it are put aside, not deleted."""
    if loads.running():
        raise loads.AlreadyRunning("New data is being loaded. Wait for that to finish, then try again")
    try:
        return snapshots.use(body.id, body.note, actor(request))
    except KeyError:
        raise HTTPException(404, "That version is no longer kept")
    except ValueError as e:
        raise bad(e)


@app.get("/api/panel")
def panel():
    return analytics.panel()


@app.get("/api/assortment")
def assortment_review(banner: str | None = None, attr: str = "All"):
    """Our items a retailer may cut, what each cut costs us, and weak competitor items to argue against."""
    try:
        return assortment.review(banner or company.profile()["start"]["banner"], attr)
    except ValueError as e:
        raise bad(e)


@app.get("/api/opportunities")
def opportunities(limit: int = 25):
    company.need("distribution", "The distribution gap list")
    return analytics.opportunities(limit)


class Ask(BaseModel):
    question: str
    sql: str | None = None
    context: dict | None = None  # the previous answer's "context", for follow-up questions


@app.post("/api/ask")
def ask(body: Ask, request: Request):
    try:
        out = nlq.ask(body.question, body.sql, body.context)
        audit.log("question", actor(request), question=body.question[:200], edited_sql=bool(body.sql),
                  follow_up=out["follow_up"], rows=out["row_count"])
        return out
    except nlq.UnsafeSQL as e:
        raise HTTPException(400, f"Blocked: {e}")
    except nlq.Busy as e:
        raise HTTPException(429, str(e))
    except nlq.NotUnderstood as e:
        audit.log("question", actor(request), question=body.question[:200], understood=False)
        return JSONResponse({"detail": e.message, "suggestions": e.suggestions}, status_code=422)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # bad SQL from a user edit
        raise HTTPException(400, f"Query failed: {e}")


@app.post("/api/report")
def run_report(request: Request):
    out = report.run()
    audit.log("report_built", actor(request), week=out["week"], pdf=out["pdf"])
    return out


@app.get("/api/report/latest")
def report_latest():
    p = config.REPORT_DIR / "latest.json"
    return json.loads(p.read_text()) if p.exists() else {}


@app.post("/api/powerbi")
def run_powerbi(request: Request):
    out = powerbi.run()
    audit.log("powerbi_export", actor(request), folder=out["folder"])
    return out


@app.get("/api/audit")
def audit_log(limit: int = 50):
    return audit.recent(min(limit, 500))


@app.get("/api/files/{path:path}")
def download(path: str):
    """Serves report and export files only."""
    target = (config.OUT_ROOT / path).resolve()
    allowed = [config.REPORT_DIR.resolve(), config.EXPORT_DIR.resolve()]
    if not any(target.is_relative_to(a) for a in allowed) or not target.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(target, filename=target.name)


# ------------------------------------------------------------------ data hub (A)
@app.get("/api/hub/sources")
def hub_sources():
    saved = [json.loads(p.read_text()) for p in sorted(config.MAPPING_DIR.glob("*.json"))]
    loads = analytics.quality()["loads"] if config.DB_PATH.exists() else []
    return {"loads": loads, "setup": _setup(), "uploads": not config.PUBLIC_DEMO, "mappings": [{"source_type": m["source_type"], "signature": m["signature"],
                                               "columns": m["columns"], "saved_at": m.get("saved_at"),
                                               "mapping": m["mapping"]} for m in saved],
            "schemas": {k: list(v) for k, v in mapping.SCHEMAS.items()}, "required": mapping.REQUIRED}


def _setup() -> dict | None:
    """What a new company folder still lacks, in order. None once there is a model."""
    if config.DB_PATH.exists():
        return None
    try:
        products, problem = len(company.read_products()), None
    except ValueError as e:
        products, problem = 0, str(e)
    return {"company": company.settings()["name"], "products": products, "problem": problem,
            "product_list": str(config.RAW_DIR / "product_master.csv")}


def _clean_pending() -> None:
    """Delete uploads nobody committed within an hour."""
    if PENDING.exists():
        cutoff, needed = time.time() - PENDING_TTL_SECONDS, loads.waiting_upload()
        for p in PENDING.iterdir():
            if p.is_file() and p.name != needed and p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)


async def _receive(file: UploadFile, suffixes: tuple[str, ...]) -> tuple[str, Path, int]:
    """Keep an uploaded file in data/pending until it is loaded: (upload id, path, size)."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in suffixes:
        raise HTTPException(400, f"Upload a {', '.join(suffixes[:-1])} or {suffixes[-1]} file")
    _clean_pending()
    PENDING.mkdir(parents=True, exist_ok=True)
    upload_id = uuid.uuid4().hex[:10]
    dest = PENDING / f"{upload_id}{suffix}"
    size = 0
    with dest.open("wb") as fh:                  # stream with a cap, never trust the declared size
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                fh.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(413, f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
            fh.write(chunk)
    return upload_id, dest, size


@app.post("/api/hub/preview")
async def hub_preview(request: Request, file: UploadFile = File(...)):
    upload_id, dest, size = await _receive(file, (".csv", ".xlsx"))
    try:
        df = await run_in_threadpool(mapping.read_any, dest)       # a big Excel file takes seconds; others carry on
    except Exception as e:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, f"Could not read the file: {e}")
    cols = list(df.columns)
    saved = mapping.load_saved(cols)
    proposal = saved or mapping.detect(cols)
    audit.log("file_previewed", actor(request), file=file.filename, bytes=size, upload_id=upload_id)
    return {"upload_id": upload_id, "filename": file.filename, "rows": len(df), "columns": cols,
            "sample": df.head(5).fillna("").to_dict(orient="records"),
            "proposal": proposal, "saved_mapping_found": saved is not None}


def _hub_file(upload_id: str) -> Path:
    if not (len(upload_id) == 10 and all(c in "0123456789abcdef" for c in upload_id)):
        raise HTTPException(400, "Bad upload id")
    src = next(PENDING.glob(f"{upload_id}.*"), None)
    if src is None:
        raise HTTPException(404, "Upload expired; upload the file again")
    return src


class Commit(BaseModel):
    upload_id: str
    filename: str
    source_type: str
    mapping: dict[str, str]   # canonical field -> file column
    approve_note: str = ""     # as in Publish
    background: bool = False   # as in Publish
    approve_gap: bool = False  # "the missing weeks are right" (growthlens/filecheck.py, holds)


def _hub_check(body: Commit, src: Path) -> tuple[dict, list[str], dict]:
    if body.source_type not in mapping.SCHEMAS:
        raise HTTPException(400, "Unknown source type")
    missing = [f for f in mapping.REQUIRED[body.source_type] if f not in body.mapping]
    if missing:
        raise HTTPException(400, f"Map the required fields first: {', '.join(missing)}")
    df = mapping.read_any(src)
    cols = list(df.columns)
    unknown = [f for f, c in body.mapping.items() if f not in mapping.SCHEMAS[body.source_type] or c not in cols]
    if unknown:
        raise HTTPException(400, f"The file has no column for: {', '.join(unknown)}")
    proposal = {"source_type": body.source_type, "missing_required": [], "unmapped_columns": [],
                "mapping": {f: {"column": c, "confidence": 1.0} for f, c in body.mapping.items()}, "score": 1.0}
    mapped = mapping.apply_mapping(df, proposal)
    try:
        return {**filecheck.check_or_first(mapped, body.source_type), **filecheck.holds(mapped, body.source_type)}, cols, proposal
    except ValueError as e:
        raise bad(e)


@app.post("/api/hub/check")
def hub_check(body: Commit):
    """What loading this file would use and leave out. Changes nothing."""
    result, _, _ = _hub_check(body, _hub_file(body.upload_id))
    return result


@app.post("/api/hub/commit")
def hub_commit(body: Commit, request: Request):
    if body.background and loads.running():               # its own file is away while it loads: say so, not "expired"
        raise loads.AlreadyRunning("Data is being loaded already. Wait for that to finish, then try again")
    src = _hub_file(body.upload_id)
    checked, cols, proposal = _hub_check(body, src)
    if not checked["usable"]:
        raise HTTPException(400, "Nothing was loaded, because none of the rows can be used. "
                                 + " ".join(filecheck.lines(checked)[1:])
                                 + (" This is the demo. A real company's files go in a folder of their own: see "
                                    "docs/REAL_DATA.md." if config.IS_DEMO else ""))
    if checked["hold"] and not (checked["approvable"] and body.approve_gap):
        raise HTTPException(400, "Nothing was loaded. " + ". ".join(checked["hold"]))
    mapping.save_mapping(cols, proposal)
    safe_name = "".join(ch for ch in Path(body.filename).stem if ch.isalnum() or ch in "-_")[:40] or "upload"
    job = {"kind": "file", "who": actor(request), "note": body.approve_note, "file": body.filename, "source_type": body.source_type,
           "upload": str(src), "save_as": f"{safe_name}_{body.upload_id}{src.suffix}", "gap": checked["hold"]}
    if body.background:
        return JSONResponse(loads.start(**job), status_code=202)
    try:
        return loads.perform(job)
    except snapshots.Held:
        raise
    except Exception as e:
        raise HTTPException(400, f"Load failed, nothing changed: {e}")


# ---------------------------------------------------------------- any other sales or price file (growthlens/anydata.py)

@app.get("/api/datasets")
def datasets():
    found = anydata.saved()
    return {"datasets": found, "brand_prices": any(map(shelf.usable, found)), "uploads": not config.PUBLIC_DEMO, "max_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
            "fields": {r: v[0] for r, v in anydata.ROLES.items()}, "sure": anydata.SURE}


class AskFile(BaseModel):
    id: str
    question: str
    context: dict | None = None


@app.post("/api/datasets/ask")
def dataset_ask(body: AskFile, request: Request):
    out = askfile.ask(body.id, body.question, body.context)
    audit.log("question", actor(request), dataset=body.id, question=body.question[:200], follow_up=out["follow_up"], rows=out["row_count"])
    return out


@app.get("/api/datasets/report")
def dataset_report(id: str, request: Request):
    """Made when asked for and not kept, so removing a dataset leaves no copy of its figures behind."""
    body, name = filereport.pdf(id)
    audit.log("report_built", actor(request), dataset=id, pdf=name)
    return Response(body, media_type="application/pdf", headers={"content-disposition": f'attachment; filename="{name}"', "cache-control": "no-store"})


@app.get("/api/datasets/view")
def dataset_view(id: str, measure: str = "", by: str = "", only: str = "", value: str = ""):
    return anyview.view(id, measure, by, only, value)


@app.get("/api/datasets/brand-prices")
def dataset_brand_prices(id: str = "", weeks: int = 13, against: str = ""):
    return shelf.view(id, weeks, against)


class OurBrands(BaseModel):
    id: str
    brands: list[str]


@app.post("/api/datasets/brands")
def dataset_brands(body: OurBrands, request: Request):
    """Which brands in a price file are ours."""
    meta = anydata.choose_brands(body.id, body.brands)
    audit.log("dataset_brands_chosen", actor(request), dataset=body.id, brands=", ".join(meta["ours"]))
    return {"ours": meta["ours"]}


async def _preview(request: Request, file: UploadFile, read, **about) -> dict:
    """Keep the file for later and say what `read` finds in it. Nothing is loaded yet."""
    upload_id, dest, size = await _receive(file, anydata.SUFFIXES)

    def work() -> dict:
        with anydata.Source([dest]) as src:
            return read(src)
    try:
        found = await run_in_threadpool(work)
    except Exception as e:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, str(e) if isinstance(e, anydata.CantRead) else "The file could not be read. Is it a normal table, with one header row?")
    audit.log("dataset_file_previewed", actor(request), file=file.filename, bytes=size, upload_id=upload_id, **about)
    return {**found, "upload_id": upload_id, "filename": file.filename}


@app.post("/api/datasets/look")
async def dataset_look(request: Request, file: UploadFile = File(...)):
    """What the columns of a new file seem to be."""
    found = await _preview(request, file, anydata.look)
    return {**found, "before": anydata.remember(found["layout"])}


class NewDataset(BaseModel):
    upload_id: str
    filename: str
    name: str
    mapping: dict[str, str]    # field (anydata.ROLES) -> file column
    comma: bool = False
    currency: str = ""
    order: str = "month"
    start: str = ""
    wide_measure: str = ""


@app.post("/api/datasets/add")
def dataset_add(body: NewDataset, request: Request):
    path = _hub_file(body.upload_id)
    options = body.model_dump(include={"comma", "currency", "order", "start", "wide_measure"})
    with anydata.Source([path]) as src:
        meta = anydata.load(src, body.name, body.mapping, options, actor(request), [Path(body.filename).name[:120]])
    path.unlink(missing_ok=True)
    audit.log("dataset_added", actor(request), dataset=meta["id"], file=body.filename, rows=meta["used"])
    return meta


class WhichDataset(BaseModel):
    id: str


@app.post("/api/datasets/more/look")
async def dataset_more_look(request: Request, id: str, file: UploadFile = File(...)):
    """What a new file would add to a dataset that is already loaded."""
    return await _preview(request, file, lambda src: anydata.check_more(id, src), dataset=id)


class MoreData(BaseModel):
    id: str
    upload_id: str
    filename: str
    how: str                   # "add" or "replace": what happens to days that are already there


@app.post("/api/datasets/more")
def dataset_more(body: MoreData, request: Request):
    path = _hub_file(body.upload_id)
    with anydata.Source([path]) as src:
        meta = anydata.add_more(body.id, src, body.how, actor(request), [Path(body.filename).name[:120]])
    path.unlink(missing_ok=True)
    audit.log("dataset_file_added", actor(request), dataset=body.id, file=body.filename, how=body.how, rows=meta["used"])
    return meta


@app.post("/api/datasets/undo")
def dataset_undo(body: WhichDataset, request: Request):
    """Take the file added last out of a dataset."""
    meta = anydata.undo_more(body.id)
    audit.log("dataset_file_taken_out", actor(request), dataset=body.id, rows=meta["used"])
    return meta


@app.post("/api/datasets/remove")
def dataset_remove(body: WhichDataset, request: Request):
    name = anydata.remove(body.id)
    audit.log("dataset_removed", actor(request), dataset=body.id)
    return {"removed": name}
