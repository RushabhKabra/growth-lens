"""Saved answers for the public demo on a small free server (docs/FREE_HOSTING.md).

The demo's data never changes once it is online, so what a page asks for is worked out once, most of it during the
build (growthlens/prebuild.py), and then sent as it is. Whatever still has to be worked out runs one request at a
time: on a tenth of a processor two at once are no quicker, and together they can run out of memory.

Only used with GL_PUBLIC_DEMO. It runs inside the checks for the key, the sign-in and the role, so a saved answer
is sent only to somebody who may see it. No answer here depends on who is asking.
"""
from __future__ import annotations

import asyncio
from datetime import date

from fastapi import Request
from fastapi.responses import Response

from growthlens import prebuild

LIGHT = ("/api/health", "/api/ready", "/api/auth/")                      # never wait behind a slow page
# who did what, files, a live forecast: always asked afresh
NEVER_SAVED = (*LIGHT, "/api/audit", "/api/report", "/api/deck", "/api/files", "/api/weather")
DATED = "/api/quality"                                      # says how late each feed is today
CHANGES = ("/api/attributes/", "/api/alerts/ack", "/api/quality/ack")
MOST, LARGEST = 400, 400_000                               # answers, and bytes in one

SAVED: dict[str, bytes] = {}
_BUSY = asyncio.Lock()


def key(request: Request) -> str | None:
    path = request.url.path
    if request.method != "GET" or path.startswith(NEVER_SAVED):
        return None
    query = sorted((k, v) for k, v in request.query_params.multi_items() if k != "n")   # n only means "ask again"
    return repr((path, query, date.today().isoformat() if path == DATED else ""))


async def serve(request: Request, call_next):
    if request.url.path.startswith(LIGHT):
        return await call_next(request)
    k = key(request)
    if k not in SAVED:
        async with _BUSY:
            if k not in SAVED:                             # somebody else may have asked for it meanwhile
                response = await call_next(request)
                if request.method != "GET" and request.url.path.startswith(CHANGES):
                    SAVED.clear()
                    prebuild.forget_answers()
                if k is None or response.status_code != 200 or response.headers.get("content-type") != "application/json":
                    return response
                body = b"".join([part async for part in response.body_iterator])
                if len(SAVED) < MOST and len(body) <= LARGEST:
                    SAVED[k] = body
                return Response(body, media_type="application/json")
    return Response(SAVED[k], media_type="application/json")
