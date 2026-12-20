"""Serving the built website from the API server, and an optional access password in front of it.

Both the real app (app.main) and the sandbox (devtools.demo_server) use these, so one web service is the whole site.
"""
from __future__ import annotations

import asyncio
import html
import secrets
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

ACCESS_COOKIE = "iris_access"
# Open to anyone, even before the access password: they show no data (the API behind them stays closed).
PUBLIC_PAGES = {"/", "/emergency", "/favicon.svg"}

ACCESS_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IRIS</title><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f8fafc;font:16px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif;color:#1e293b}
form{width:min(92vw,380px);background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:32px;box-shadow:0 2px 8px rgba(15,23,42,.06)}
h1{margin:0 0 4px;font-size:22px;color:#1c4143}p{margin:0 0 20px;font-size:14px;color:#475569}
label{display:block;font-size:14px;font-weight:600;margin-bottom:6px}
input{box-sizing:border-box;width:100%;height:44px;border:1px solid #cbd5e1;border-radius:8px;padding:0 12px;font-size:15px}
button{margin-top:16px;width:100%;height:44px;border:0;border-radius:8px;background:#1e4d4f;color:#fff;font-size:15px;font-weight:600;cursor:pointer}
.err{color:#b91c1c;font-size:14px;margin:10px 0 0}.note{margin:18px 0 0;font-size:12px;color:#64748b}</style></head>
<body><form method="post" action="/__access"><h1>IRIS</h1>
<p>This prototype is for invited reviewers only. Enter the access password you were given.</p>
<label for="pw">Access password</label><input id="pw" name="password" type="password" autocomplete="current-password" autofocus required>
<input type="hidden" name="next" value="{next}">{error}<button type="submit">Continue</button>
<p class="note">A student mental-health support prototype. Not clinically reviewed and not for real use.
If you need help right now, call 112 or Tele-MANAS 14416.</p></form></body></html>"""


def add_access_gate(app: FastAPI, password: str, secure: bool) -> str:
    """Put an access password in front of everything except the public pages. Returns the cookie value that lets a request through
    (a new one on every start, so after a restart people type the password again)."""
    token = secrets.token_urlsafe(32)

    def page(next_path: str, error: bool = False, status: int = 200) -> HTMLResponse:
        err = '<p class="err" role="alert">That password is not right.</p>' if error else ""
        return HTMLResponse(ACCESS_PAGE.replace("{next}", html.escape(next_path, quote=True)).replace("{error}", err), status_code=status,
                            headers={"Cache-Control": "no-store"})

    @app.middleware("http")
    async def _access_password(request, call_next):
        path = request.url.path
        if path == "/api/health":                                   # the host's health check
            return await call_next(request)
        if request.method == "GET" and (path in PUBLIC_PAGES or path.startswith("/assets/")):
            return await call_next(request)                         # the landing page, emergency help and the site's own files; no data
        if path == "/__access" and request.method == "POST":
            form = parse_qs((await request.body()).decode("utf-8", "replace"))
            pw = (form.get("password") or [""])[0]
            nxt = (form.get("next") or ["/"])[0]
            if not nxt.startswith("/") or nxt.startswith("//"):     # only paths on this site, never another site
                nxt = "/"
            if not secrets.compare_digest(pw, password):
                await asyncio.sleep(1.0)                            # slows down guessing
                return page(nxt, error=True, status=401)
            res = RedirectResponse(nxt, status_code=303)
            res.set_cookie(ACCESS_COOKIE, token, httponly=True, samesite="lax", secure=secure, max_age=12 * 3600)
            return res
        if secrets.compare_digest(request.cookies.get(ACCESS_COOKIE, ""), token):
            return await call_next(request)
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Access password required."}, status_code=401)
        return page(path if request.method == "GET" else "/", status=401)

    return token


def serve_website(app: FastAPI, web_dir: str) -> None:
    """Files from the built site; any other page is the single-page app (React Router handles it). Unknown /api paths stay 404.
    Call it after every API router is included: the catch-all must come last."""
    web = Path(web_dir).resolve()
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def _website(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (web / path).resolve()
        if path and f.is_file() and web in f.parents:
            return FileResponse(f)
        return FileResponse(web / "index.html")
