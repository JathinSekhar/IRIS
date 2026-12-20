"""The behaviour-over-time rules: check-in scores and message ratings over time, rules only."""
import uuid
from datetime import date, datetime, timedelta, timezone

from app.models import CheckIn, Message, Prediction, User
from app.services import trend
from tests.test_messages import env  # noqa: F401

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def _user(s) -> User:
    u = User(id=uuid.uuid4(), email=f"{uuid.uuid4().hex[:8]}@example.com", full_name="Test Student", date_of_birth=date(2002, 1, 1))
    s.add(u)
    s.commit()
    return u


def _checkin(s, user, days_ago, phq, gad, floor="none", skipped=False, drop=()):
    scores = {"phq9": {"score": phq}, "gad7": {"score": gad}, "safety": {"urgency_floor": floor}}
    for k in drop:
        scores.pop(k)
    s.add(CheckIn(user_id=user.id, skipped=skipped, questionnaire_version="t", scores={} if skipped else scores,
                  baseline_risk="unknown" if skipped else "medium", created_at=NOW - timedelta(days=days_ago)))
    s.commit()


def _message(s, user, days_ago, urgency):
    when = NOW - timedelta(days=days_ago)
    m = Message(user_id=user.id, text="t", created_at=when)
    s.add(m)
    s.flush()
    s.add(Prediction(message_id=m.id, model_version="t", policy_version="t", rule_level="none", baseline_floor="none", initial_urgency=urgency,
                     urgency=urgency, route="t", created_at=when))
    s.commit()


def test_no_data_is_unknown(env):
    with env() as s:
        t = trend.compute(s, _user(s).id, NOW)
    assert t.status == "unknown" and t.weekly == [0, 0, 0, 0] and t.message_worse is False


def test_phq_rise_of_five_is_worse(env):
    with env() as s:
        u = _user(s)
        _checkin(s, u, 20, 12, 8)
        _checkin(s, u, 0, 17, 8)
        t = trend.compute(s, u.id, NOW)
    assert t.status == "worse" and any("PHQ-9 went from 12 to 17" in r for r in t.reasons)


def test_rise_of_four_is_steady(env):
    with env() as s:
        u = _user(s)
        _checkin(s, u, 20, 12, 8)
        _checkin(s, u, 0, 16, 8)
        assert trend.compute(s, u.id, NOW).status == "steady"


def test_safety_floor_rise_is_worse(env):
    with env() as s:
        u = _user(s)
        _checkin(s, u, 20, 12, 8, "none")
        _checkin(s, u, 0, 12, 8, "medium")
        assert trend.compute(s, u.id, NOW).status == "worse"


def test_messages_rising_is_worse(env):
    with env() as s:
        u = _user(s)
        for d in (2, 5, 9):
            _message(s, u, d, "medium")
        _message(s, u, 20, "high")
        t = trend.compute(s, u.id, NOW)
    assert t.status == "worse" and t.message_worse is True


def test_two_messages_but_not_more_than_before_is_steady(env):
    with env() as s:
        u = _user(s)
        for d in (2, 5, 18, 22):
            _message(s, u, d, "medium")
        t = trend.compute(s, u.id, NOW)
    assert t.message_worse is False and t.status == "steady"


def test_low_messages_do_not_count(env):
    with env() as s:
        u = _user(s)
        for d in (1, 2, 3, 4):
            _message(s, u, d, "low")
        assert trend.compute(s, u.id, NOW).message_worse is False


def test_boundary_message_counted_once(env):
    with env() as s:
        u = _user(s)
        _message(s, u, 14, "medium")
        t = trend.compute(s, u.id, NOW)
    assert sum(t.weekly) == 1


def test_drop_is_better_and_never_worse(env):
    with env() as s:
        u = _user(s)
        _checkin(s, u, 20, 20, 15)
        _checkin(s, u, 0, 14, 15)
        assert trend.compute(s, u.id, NOW).status == "better"


def test_missing_scale_is_ignored(env):
    with env() as s:
        u = _user(s)
        _checkin(s, u, 20, 12, 8, drop=("gad7",))
        _checkin(s, u, 0, 12, 20)
        t = trend.compute(s, u.id, NOW)
    assert t.status == "steady" and not any("GAD-7" in r for r in t.reasons)


def test_skipped_checkins_ignored(env):
    with env() as s:
        u = _user(s)
        _checkin(s, u, 20, 12, 8)
        _checkin(s, u, 5, 0, 0, skipped=True)
        _checkin(s, u, 0, 12, 8)
        assert len(trend.compute(s, u.id, NOW).checkins) == 2
