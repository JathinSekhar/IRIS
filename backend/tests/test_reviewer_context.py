"""Reviewer context: a current-status line and week-by-week messages in the trend, the whole chat around a message, and an AI note per message."""
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.main import app
from app.models import AuditLog, User
from app.services import trend
from devtools import demo_data as dd
from tests.test_messages import CALM, REVIEW_LEVEL, env, make_reviewer, send, signup  # noqa: F401
from tests.test_trend_ai_notes import _ai

CHAT_A = "11111111-1111-1111-1111-111111111111"
CHAT_B = "22222222-2222-2222-2222-222222222222"


def _uid(env, email):
    with env() as s:
        return str(s.scalar(select(User).where(User.email == email)).id)


def _say(c, text, chat):
    r = c.post("/api/messages", json={"text": text, "conversation_id": chat})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_trend_says_where_the_student_is_now(env):
    with TestClient(app) as c:
        signup(c, dd.HIGH.signup, dd.HIGH.answers)
        make_reviewer(c, env)
        t = c.get(f"/api/reviewer/students/{_uid(env, dd.HIGH.signup['email'])}").json()["trend"]
    assert "High risk" in t["summary"] and "safety screen high" in t["summary"]
    assert "No worrying messages in the last 2 weeks" in t["summary"]


def test_trend_without_a_check_in_says_so(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup)
        send(c, REVIEW_LEVEL)
        make_reviewer(c, env)
        t = c.get(f"/api/reviewer/students/{_uid(env, dd.NORMAL.signup['email'])}").json()["trend"]
    assert t["summary"].startswith("No completed check-in yet") and "Worrying messages on 1 day" in t["summary"]


def test_each_week_lists_the_worrying_messages_it_counts(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup)
        send(c, CALM)
        send(c, REVIEW_LEVEL)
        make_reviewer(c, env)
        t = c.get(f"/api/reviewer/students/{_uid(env, dd.NORMAL.signup['email'])}").json()["trend"]
    assert len(t["weeks"]) == 4 and [len(w["messages"]) for w in t["weeks"]] == t["weekly"]
    assert [m["text"] for m in t["weeks"][-1]["messages"]] == [REVIEW_LEVEL]       # the calm one is not counted
    assert t["weeks"][0]["start"] < t["weeks"][-1]["start"]


def test_an_opened_message_comes_with_its_whole_chat(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup)
        first = _say(c, CALM, CHAT_A)
        _say(c, "Something in another chat", CHAT_B)
        second = _say(c, REVIEW_LEVEL, CHAT_A)
        make_reviewer(c, env)
        m = c.get(f"/api/reviewer/messages/{second}").json()
    assert [t["id"] for t in m["conversation"]] == [first, second]
    assert m["conversation"][0]["text"] == CALM and m["conversation"][0]["reply"]


def test_ai_note_for_one_message_is_audited_and_labelled(env, monkeypatch):
    sent = _ai(monkeypatch, content='{"note": "Says nobody would notice if he were gone. Possible hopelessness."}')
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup)
        mid = _say(c, REVIEW_LEVEL, CHAT_A)
        make_reviewer(c, env)
        r = c.post(f"/api/reviewer/messages/{mid}/ai-note").json()
    assert r["available"] is True and r["note"].startswith("Says nobody") and "can be wrong" in r["disclosure"]
    assert REVIEW_LEVEL in sent[0]["messages"][-1]["content"]
    with env() as s:
        assert "ai_note" in [a.action for a in s.scalars(select(AuditLog))]


def test_ai_note_off_or_broken_is_just_not_available(env, monkeypatch):
    _ai(monkeypatch, content="not json at all")
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup)
        mid = _say(c, REVIEW_LEVEL, CHAT_A)
        assert c.post(f"/api/reviewer/messages/{mid}/ai-note").status_code == 403      # students cannot ask
        make_reviewer(c, env)
        assert c.post(f"/api/reviewer/messages/{mid}/ai-note").json()["available"] is False
        monkeypatch.setattr(settings, "llm_enabled", False)
        assert c.post(f"/api/reviewer/messages/{mid}/ai-note").json() == {"available": False, "note": None, "disclosure": trend.AI_NOTE_DISCLOSURE}
