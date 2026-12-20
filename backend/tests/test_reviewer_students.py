"""The student-first reviewer screen: one row per student, one record with everything, and a 'reviewed' state."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, DoctorOffer, User
from devtools import demo_data as dd
from tests.test_messages import REVIEW_LEVEL, env, login, make_reviewer, send, signup  # noqa: F401


def _uid(env, email):
    with env() as s:
        return str(s.scalar(select(User).where(User.email == email)).id)


def _three_students(c):
    signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
    c.post("/api/auth/logout")
    signup(c, dd.HIGH.signup, dd.HIGH.answers)
    c.post("/api/checkin", json={"answers": dd.HIGH.answers})          # a second check-in: still one row
    send(c, REVIEW_LEVEL)
    c.post("/api/auth/logout")
    signup(c, dd.MEDIUM.signup, dd.MEDIUM.answers)


def test_one_row_per_student_by_priority(env):
    with TestClient(app) as c:
        _three_students(c)
        make_reviewer(c, env)
        rows = c.get("/api/reviewer/students").json()
    names = [r["full_name"] for r in rows]
    assert names == [dd.HIGH.signup["full_name"], dd.MEDIUM.signup["full_name"], dd.NORMAL.signup["full_name"]]
    top = rows[0]
    assert top["priority"] == "high" and top["waiting_messages"] == 1 and top["oldest_waiting_at"] is not None
    assert top["reviewed"] is False and top["reviewed_at"] is None and set(top) >= {"user_id", "worse", "last_activity_at"}


def test_record_has_contacts_checkin_trend_and_messages_and_is_audited(env):
    with TestClient(app) as c:
        _three_students(c)
        make_reviewer(c, env)
        uid = _uid(env, dd.HIGH.signup["email"])
        r = c.get(f"/api/reviewer/students/{uid}").json()
    s = dd.HIGH.signup
    assert r["full_name"] == s["full_name"] and r["phone"] == s["phone"] and r["emergency_contact"] == s["emergency_contact"]
    assert r["age"] >= 18 and r["occupation"] == "Student" and r["checkin"]["baseline_risk"] == "high"
    assert r["trend"]["status"] in ("worse", "steady", "better", "unknown")
    assert [m["text"] for m in r["messages"]] == [REVIEW_LEVEL] and r["messages"][0]["priority"] == "high"   # the High check-in floor raises it
    with env() as db:
        assert "view_student" in [a.action for a in db.scalars(select(AuditLog))]


def test_mark_reviewed_holds_until_something_new_happens(env):
    with TestClient(app) as c:
        signup(c, dd.HIGH.signup, dd.HIGH.answers)
        make_reviewer(c, env)
        uid = _uid(env, dd.HIGH.signup["email"])
        assert c.post(f"/api/reviewer/students/{uid}/reviewed").status_code == 200
        row = c.get("/api/reviewer/students").json()[0]
        assert row["reviewed"] is True and row["reviewed_at"] is not None
        login(c, dd.HIGH.signup)
        send(c, REVIEW_LEVEL)
        login(c, dd.REVIEWER)
        assert c.get("/api/reviewer/students").json()[0]["reviewed"] is False


def test_offer_a_doctor_from_the_student_page(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        make_reviewer(c, env)
        uid = _uid(env, dd.NORMAL.signup["email"])
        assert c.post(f"/api/reviewer/students/{uid}/offer-doctor").json()["offered"] is True
    with env() as s:
        assert s.scalar(select(DoctorOffer)).reason == "reviewer"


def test_students_routes_are_reviewer_only(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        uid = _uid(env, dd.NORMAL.signup["email"])
        assert c.get("/api/reviewer/students").status_code == 403
        assert c.get(f"/api/reviewer/students/{uid}").status_code == 403
        assert c.post(f"/api/reviewer/students/{uid}/reviewed").status_code == 403
        make_reviewer(c, env)
        assert c.get("/api/reviewer/students/00000000-0000-0000-0000-000000000000").status_code == 404

