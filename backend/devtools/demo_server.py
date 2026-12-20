"""Local test sandbox:   python -m devtools.demo_server   ->  API on http://127.0.0.1:8000

Runs the REAL IRIS backend with two substitutions so you can test by hand with no Supabase and no email:
  * a throwaway SQLite database, deleted and re-created on every start;
  * an in-memory stand-in for Supabase Auth (devtools/fake_auth.py).
It pre-creates only the reviewer (see devtools/demo_data.py). The three demo patients are signed up by hand.

SAFETY: this refuses to start unless it has switched the app to the local SQLite file, so it can never write to a real database.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
DB_FILE = HERE / "demo.db"

# Must happen before the app reads its settings. Environment variables override backend/.env, so Supabase is never reached.
os.environ["IRIS_DATABASE_URL"] = "sqlite:///" + DB_FILE.as_posix()
os.environ["IRIS_SUPABASE_URL"] = ""
os.environ["IRIS_SUPABASE_ANON_KEY"] = ""
sys.path.insert(0, str(BACKEND))

import uvicorn  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app import db  # noqa: E402
from app.auth_service import get_auth_service  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from devtools.demo_data import DOCTOR, DOCTORS, READY_USERS, REVIEWER, REVIEWERS  # noqa: E402
from devtools.fake_auth import FakeAuth  # noqa: E402

if not db.IS_SQLITE or "demo.db" not in str(db.DATABASE_URL):
    raise SystemExit("refusing to start: the demo sandbox must use its own local SQLite file")

import secrets  # noqa: E402

from devtools import fake_auth  # noqa: E402

# A fresh signing secret on every start: the fixed test secret is public in this repository, so tokens could otherwise be forged.
fake_auth.TEST_SECRET = secrets.token_urlsafe(48)
fake = FakeAuth()

# ---- online mode (used by the Dockerfile; all off by default) --------------------------------------------------------------------------------
#   IRIS_DEMO_WEB_DIR   the built website (frontend/dist): served from this same server, so one service is the whole demo
#   IRIS_DEMO_PASSWORD  an access password for EVERYTHING (a small password page, then a cookie), so only invited reviewers can open it
#   IRIS_DEMO_HOST / PORT  where to listen (a host such as Render sets PORT)
WEB_DIR = os.environ.get("IRIS_DEMO_WEB_DIR")
ACCESS_PASSWORD = os.environ.get("IRIS_DEMO_PASSWORD", "")

from app.web import ACCESS_COOKIE, add_access_gate, serve_website  # noqa: E402

ACCESS_TOKEN = add_access_gate(app, ACCESS_PASSWORD, os.environ.get("IRIS_COOKIE_SECURE") == "true") if ACCESS_PASSWORD else ""
# The sandbox creates its reviewer and doctor through its own API, so those set-up calls carry the access password too.
_SETUP_HEADERS = {"Cookie": f"{ACCESS_COOKIE}={ACCESS_TOKEN}"} if ACCESS_PASSWORD else {}
if WEB_DIR:
    serve_website(app, WEB_DIR)
app.dependency_overrides[get_auth_service] = lambda: fake


def seed_reviewer(account: dict = REVIEWER) -> None:
    """Create a reviewer through the normal sign-up path, then promote the profile (the role lives only in our database)."""
    from fastapi.testclient import TestClient
    with TestClient(app, headers=_SETUP_HEADERS) as c:
        r = c.post("/api/auth/register", json=account)
        if r.status_code != 201:
            raise SystemExit(f"could not create the reviewer: {r.status_code} {r.text}")
    with db.SessionLocal() as s:
        user = s.scalar(select(User).where(User.email == account["email"]))
        user.role = "reviewer"
        s.commit()


def seed_doctor(account: dict, profile: dict) -> None:
    """The same path for a test doctor: sign up normally, then the backend sets the role and the profile."""
    from fastapi.testclient import TestClient
    from app.models import DoctorProfile
    with TestClient(app, headers=_SETUP_HEADERS) as c:
        r = c.post("/api/auth/register", json=account)
        if r.status_code != 201:
            raise SystemExit(f"could not create the doctor: {r.status_code} {r.text}")
    with db.SessionLocal() as s:
        user = s.scalar(select(User).where(User.email == account["email"]))
        user.role = "doctor"
        s.add(DoctorProfile(user_id=user.id, **profile))
        s.commit()


def seed_patient(user) -> None:
    """A ready-made patient: sign up, consent and check in through the real API, exactly as a person would."""
    from fastapi.testclient import TestClient
    from app.config import settings
    with TestClient(app, base_url="https://testserver") as c:   # https: online the login cookie is Secure and plain http drops it
        if ACCESS_PASSWORD:
            c.cookies.set(ACCESS_COOKIE, ACCESS_TOKEN)   # in the jar, not a fixed header, so the login cookie is sent too
        steps = [("/api/auth/register", user.signup), ("/api/consent", {"version": settings.consent_version}), ("/api/checkin", {"answers": user.answers})]
        for i, (path, body) in enumerate(steps):
            if i == 2 and user.key == "ready_high":
                from devtools.demo_history import add_history
                add_history(c, db.SessionLocal)          # two weeks of history first, so the reviewer sees "Getting worse"
            r = c.post(path, json=body)
            if r.status_code not in (200, 201):
                raise SystemExit(f"could not create {user.signup['email']}: {path} {r.status_code} {r.text}")


if __name__ == "__main__":
    for suffix in ("", "-journal", "-wal", "-shm"):
        Path(str(DB_FILE) + suffix).unlink(missing_ok=True)
    for account in REVIEWERS:
        seed_reviewer(account)
    for account, profile in DOCTORS:
        seed_doctor(account, profile)
    for user in READY_USERS:
        seed_patient(user)
    print("Sandbox ready.", len(REVIEWERS), "reviewers,", len(DOCTORS), "doctors and", len(READY_USERS), "ready-made patients (logins in docs/DEMO_ACCOUNTS.md); first reviewer:",
          REVIEWER["email"], "| first doctor:", DOCTOR["email"], flush=True)
    host, port = os.environ.get("IRIS_DEMO_HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    if WEB_DIR:
        print(f"Website and API on http://{host}:{port}" + ("  (access password on)" if ACCESS_PASSWORD else "  (NO access password)"), flush=True)
    else:
        print(f"API on http://{host}:{port}  |  start the website with: cd frontend && npm run dev", flush=True)
    uvicorn.run(app, host=host, port=port, log_level="warning")
