"""When a student is getting worse: an early check-in nudge and a doctor offer. A better trend changes nothing."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import CheckIn, DoctorOffer, Message, Prediction, User
from devtools import demo_data as dd
from tests.test_messages import REVIEW_LEVEL, env, send, signup  # noqa: F401

CALM_CHAT = "I have exams next week and I am struggling to study"


def _age_checkins(env, days):
    with env() as s:
        u = s.scalar(select(User).where(User.email == dd.NORMAL.signup["email"]))
        for c in s.scalars(select(CheckIn).where(CheckIn.user_id == u.id)):
            c.created_at = datetime.now(timezone.utc) - timedelta(days=days)
        s.commit()


def worrying(c, env, days_ago):
    """A worrying message, dated `days_ago` days back: the trend counts days, so each one lands on a different day."""
    m = send(c, REVIEW_LEVEL)
    with env() as s:
        when = datetime.now(timezone.utc) - timedelta(days=days_ago)
        s.get(Message, m["id"]).created_at = when
        s.scalar(select(Prediction).where(Prediction.message_id == m["id"])).created_at = when
        s.commit()


def _trend_offers(env):
    with env() as s:
        return s.scalars(select(DoctorOffer).where(DoctorOffer.reason == "trend")).all()


def test_worse_messages_make_checkin_due_early(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        _age_checkins(env, 5)
        assert c.get("/api/auth/me").json()["checkin"]["state"] == "ok"
        for d in (0, 1, 2):
            worrying(c, env, d)
        assert c.get("/api/auth/me").json()["checkin"]["state"] == "due"


def test_no_early_nudge_within_three_days(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        _age_checkins(env, 1)
        for d in (0, 1, 2):
            worrying(c, env, d)
        assert c.get("/api/auth/me").json()["checkin"]["state"] == "ok"


def test_no_nudge_when_steady(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        _age_checkins(env, 5)
        for _ in range(3):
            send(c, CALM_CHAT)
        assert c.get("/api/auth/me").json()["checkin"]["state"] == "ok"
        assert _trend_offers(env) == []


def test_trend_offer_made_once(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        for d in (0, 1, 2):
            worrying(c, env, d)
        assert len(_trend_offers(env)) == 1
        worrying(c, env, 3)
        assert len(_trend_offers(env)) == 1


def test_no_trend_offer_within_seven_days_of_dismissal(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        for d in (0, 1, 2):
            worrying(c, env, d)
        offer = _trend_offers(env)[0]
        assert c.post(f"/api/consults/offer/{offer.id}/dismiss").status_code == 204
        with env() as s:
            s.get(DoctorOffer, offer.id).resolved_at = datetime.now(timezone.utc) - timedelta(days=2)
            s.commit()
        worrying(c, env, 3)
        assert len(_trend_offers(env)) == 1
        with env() as s:
            s.get(DoctorOffer, offer.id).resolved_at = datetime.now(timezone.utc) - timedelta(days=8)
            s.commit()
        worrying(c, env, 4)
        assert len(_trend_offers(env)) == 2


def test_better_trend_makes_no_offer_and_lowers_nothing(env):
    with TestClient(app) as c:
        signup(c, dd.MEDIUM.signup, dd.MEDIUM.answers)
        with env() as s:
            u = s.scalar(select(User).where(User.email == dd.MEDIUM.signup["email"]))
            s.add(CheckIn(user_id=u.id, questionnaire_version="t", baseline_risk="high", created_at=datetime.now(timezone.utc) - timedelta(days=20),
                          scores={"phq9": {"score": 27}, "gad7": {"score": 21}, "safety": {"urgency_floor": "none"}}))
            s.commit()
        m = send(c, CALM_CHAT)
        with env() as s:
            before = s.scalar(select(Prediction).where(Prediction.message_id == m["id"])).urgency
        assert _trend_offers(env) == []
        c.get("/api/auth/me")
        with env() as s:
            assert s.scalar(select(Prediction).where(Prediction.message_id == m["id"])).urgency == before


def test_a_burst_in_one_evening_is_not_a_trend(env):
    with TestClient(app) as c:
        signup(c, dd.NORMAL.signup, dd.NORMAL.answers)
        for _ in range(4):
            send(c, REVIEW_LEVEL)
        assert _trend_offers(env) == []
