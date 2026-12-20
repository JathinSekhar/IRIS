"""Reviewers and doctors see behaviour over time; the student never does."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import CheckIn, User
from devtools import demo_data as dd
from tests.test_consult import DOCTOR2, add_doctor
from tests.test_consult_chat import accepted_case, doctor_login
from tests.test_messages import env, make_reviewer, signup  # noqa: F401

SLIDING = {**dd.MEDIUM.signup, "email": "sliding@example.com"}
STEADY = {**dd.MEDIUM.signup, "email": "steady@example.com"}


def _older_calm_checkin(env, email, days=16):
    with env() as s:
        u = s.scalar(select(User).where(User.email == email))
        s.add(CheckIn(user_id=u.id, questionnaire_version="t", baseline_risk="low", created_at=datetime.now(timezone.utc) - timedelta(days=days),
                      scores={"phq9": {"score": 0}, "gad7": {"score": 0}, "safety": {"urgency_floor": "none"}}))
        s.commit()


def test_queue_marks_and_lifts_students_getting_worse(env):
    with TestClient(app) as c:
        signup(c, SLIDING, dd.MEDIUM.answers)
        c.post("/api/auth/logout")
        signup(c, STEADY, dd.MEDIUM.answers)           # newer, so it would normally be listed first
        _older_calm_checkin(env, SLIDING["email"])
        make_reviewer(c, env)
        rows = [r for r in c.get("/api/reviewer/checkins").json() if r["baseline_risk"] == "medium"]
    assert rows[0]["user_name"] == SLIDING["full_name"] and rows[0]["worse"] is True
    steady_rows = [r for r in rows if r["id"] != rows[0]["id"] and r["worse"] is False]
    assert steady_rows, "the student who is not getting worse is not marked"


def test_record_includes_trend(env):
    with TestClient(app) as c:
        signup(c, SLIDING, dd.MEDIUM.answers)
        _older_calm_checkin(env, SLIDING["email"])
        make_reviewer(c, env)
        latest = c.get("/api/reviewer/checkins").json()[0]["id"]
        t = c.get(f"/api/reviewer/checkins/{latest}").json()["trend"]
    assert t["status"] == "worse" and any("PHQ-9" in r for r in t["reasons"]) and len(t["weekly"]) == 4


def test_doctor_sees_trend_only_for_accepted_case(env):
    with TestClient(app) as c:
        case_id = accepted_case(c, env)
        assert c.get(f"/api/doctor/cases/{case_id}").json()["trend"]["status"] in ("worse", "steady", "better", "unknown")
        add_doctor(c, env, DOCTOR2)
        doctor_login(c, DOCTOR2)
        assert c.get(f"/api/doctor/cases/{case_id}").status_code == 404


def test_student_cannot_read_trend(env):
    with TestClient(app) as c:
        signup(c, SLIDING, dd.MEDIUM.answers)
        _older_calm_checkin(env, SLIDING["email"])
        assert "trend" not in c.get("/api/auth/me").text and "trend" not in c.get("/api/profile").text
        assert c.get("/api/reviewer/checkins").status_code == 403
