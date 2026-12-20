"""Behaviour over time: is a student getting worse, steady or better? Rules only, from data IRIS already trusts.

* Check-ins: the latest completed check-in against the one before (PHQ-9, GAD-7, and the C-SSRS safety floor).
* Messages: days with a medium-or-high rated message in the last 14 days against the 14 days before (a burst in one evening counts once).

A better trend is information only: it never lowers a priority. The AI never decides any of this.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CheckIn, Message, Prediction
from ..schemas import TrendCheckin, TrendOut

SCORE_RISE = 5            # a commonly used "meaningful change" on PHQ-9 and GAD-7
WINDOW_DAYS = 14
MIN_RECENT = 2
EARLY_CHECKIN_DAYS = 3
_FLOOR = {"none": 0, "medium": 1, "high": 2}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _day(dt: datetime) -> str:
    return f"{dt.day} {dt:%b}"


def _score(c: CheckIn, scale: str) -> int | None:
    v = (c.scores or {}).get(scale)
    return v.get("score") if isinstance(v, dict) and isinstance(v.get("score"), int) else None


def _floor(c: CheckIn) -> str:
    f = ((c.scores or {}).get("safety") or {}).get("urgency_floor", "none")
    return f if f in _FLOOR else "none"


def compute(db: Session, user_id: uuid.UUID, now: datetime | None = None) -> TrendOut:
    now = now or datetime.now(timezone.utc)
    done = db.scalars(select(CheckIn).where(CheckIn.user_id == user_id, CheckIn.skipped.is_(False)).order_by(CheckIn.created_at)).all()
    since = now - timedelta(days=2 * WINDOW_DAYS)
    rated = db.execute(
        select(Message.created_at, Prediction.urgency).join(Prediction, Prediction.message_id == Message.id)
        .where(Message.user_id == user_id, Message.created_at > since)
    ).all()

    reasons: list[str] = []
    worse = better = False

    if len(done) >= 2:
        prev, last = done[-2], done[-1]
        when = _day(_aware(prev.created_at))
        for scale, label in (("phq9", "PHQ-9"), ("gad7", "GAD-7")):
            a, b = _score(prev, scale), _score(last, scale)
            if a is None or b is None:
                continue
            if b - a >= SCORE_RISE:
                worse = True
                reasons.append(f"{label} went from {a} to {b} since the check-in on {when}")
            elif a - b >= SCORE_RISE:
                better = True
                reasons.append(f"{label} went down from {a} to {b} since the check-in on {when}")
        if _FLOOR[_floor(last)] > _FLOOR[_floor(prev)]:
            worse = True
            reasons.append(f"The safety screen went from {_floor(prev)} to {_floor(last)} since the check-in on {when}")

    cut = now - timedelta(days=WINDOW_DAYS)
    concerning = [_aware(at) for at, urgency in rated if urgency in ("medium", "high")]
    recent = len({at.date() for at in concerning if at > cut})
    before = len({at.date() for at in concerning if at <= cut})
    message_worse = recent >= MIN_RECENT and recent > before
    if message_worse:
        worse = True
        reasons.append(f"Worrying messages on {recent} days in the last 2 weeks, up from {before}")
    highs = sum(1 for at, urgency in rated if urgency == "high" and _aware(at) > cut)
    if highs:
        reasons.append(f"{highs} high-priority message{'s' if highs > 1 else ''} in the last 2 weeks")

    weekly = [sum(1 for at in concerning if now - timedelta(days=7 * (4 - i)) < at <= now - timedelta(days=7 * (3 - i))) for i in range(4)]

    if worse:
        status = "worse"
    elif len(done) < 2 and len(rated) < 3:
        status = "unknown"
    elif better:
        status = "better"
    else:
        status = "steady"

    points = [TrendCheckin(created_at=_aware(c.created_at), phq9=_score(c, "phq9"), gad7=_score(c, "gad7"), risk=c.baseline_risk) for c in done[-6:]]
    return TrendOut(status=status, reasons=reasons, checkins=points, weekly=weekly, message_worse=message_worse)
