"""AI notes: only on request, only message text goes out, audited, and a failure just means no notes."""
import json

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.main import app
from app.models import AuditLog, Message, User
from app.services import trend
from devtools import demo_data as dd
from tests.test_consult import DOCTOR2, add_doctor
from tests.test_consult_chat import accepted_case, doctor_login
from tests.test_messages import env, make_reviewer, send, signup  # noqa: F401

GOOD = json.dumps({"worries": [{"label": "exams", "count": 2}, {"label": "sleep", "count": 1}],
                   "warning_signs": [{"label": "hopelessness", "count": 1}]})


class _Reply:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": self.content}}]}


def _ai(monkeypatch, content=GOOD, on=True):
    sent = []
    monkeypatch.setattr(settings, "llm_enabled", on)
    monkeypatch.setattr(settings, "groq_api_key", "test-key-not-real")
    monkeypatch.setattr(trend.httpx, "post", lambda url, **kw: sent.append(kw["json"]) or _Reply(content))
    return sent


def _student_with_chat(c):
    signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
    send(c, "Exams are next week and I can't sleep properly.")


def _notes(c, env):
    make_reviewer(c, env)
    checkin_id = c.get("/api/reviewer/checkins").json()[0]["id"]
    return c.post(f"/api/reviewer/checkins/{checkin_id}/ai-notes")


def test_reviewer_gets_notes_and_request_is_audited(env, monkeypatch):
    _ai(monkeypatch)
    with TestClient(app) as c:
        _student_with_chat(c)
        got = _notes(c, env).json()
    assert got["available"] is True and [w["label"] for w in got["worries"]] == ["exams", "sleep"]
    assert got["disclosure"] == "AI notes. They can be wrong: check the messages."
    with env() as s:
        assert "ai_notes" in [a.action for a in s.scalars(select(AuditLog))]


def test_only_message_text_is_sent(env, monkeypatch):
    sent = _ai(monkeypatch)
    with TestClient(app) as c:
        _student_with_chat(c)
        _notes(c, env)
    body = json.dumps(sent)
    assert "can't sleep properly" in body
    s = dd.NORMAL.signup
    for private in (s["full_name"], s["email"], s["phone"], s["emergency_contact"]):
        assert private not in body


def test_ai_off_is_unavailable(env, monkeypatch):
    sent = _ai(monkeypatch, on=False)
    with TestClient(app) as c:
        _student_with_chat(c)
        r = _notes(c, env)
    assert r.status_code == 200 and r.json()["available"] is False and r.json()["worries"] == [] and sent == []


def test_empty_notes_are_unavailable(env, monkeypatch):
    _ai(monkeypatch, '{"worries": [], "warning_signs": []}')
    with TestClient(app) as c:
        _student_with_chat(c)
        assert _notes(c, env).json()["available"] is False


def test_bad_json_is_unavailable(env, monkeypatch):
    _ai(monkeypatch, "not json")
    with TestClient(app) as c:
        _student_with_chat(c)
        r = _notes(c, env)
    assert r.status_code == 200 and r.json()["available"] is False


def test_students_and_other_doctors_cannot_get_notes(env, monkeypatch):
    _ai(monkeypatch)
    with TestClient(app) as c:
        case_id = accepted_case(c, env)
        with env() as s:
            student = s.scalar(select(User).where(User.email == dd.NORMAL.signup["email"]))
            s.add(Message(user_id=student.id, text="I keep worrying about my exams"))
            s.commit()
        assert c.post(f"/api/doctor/cases/{case_id}/ai-notes").json()["available"] is True
        add_doctor(c, env, DOCTOR2)
        doctor_login(c, DOCTOR2)
        assert c.post(f"/api/doctor/cases/{case_id}/ai-notes").status_code == 404
        c.post("/api/auth/logout")
        c.post("/api/auth/login", json={"email": dd.NORMAL.signup["email"], "password": dd.NORMAL.signup["password"]})
        assert c.post("/api/reviewer/checkins/1/ai-notes").status_code == 403
