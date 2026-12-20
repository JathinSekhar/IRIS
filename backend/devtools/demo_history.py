"""Two weeks of history for the ready-made high-risk patient, so the demo shows "Getting worse" with reasons.

Used by the sandbox and by its test. Posts through the real API (as the person would), then moves the rows back in time.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import CheckIn, Message, Prediction
from devtools import demo_data as dd

OLDER_CHECKIN_DAYS = 16
DEMO_CHAT = "0f1e2d3c-4b5a-4968-8776-655443322110"        # one fictional chat, so the reviewer sees the messages in context
WORRYING = [(10, "I feel like a burden to everyone"), (6, "I hate my life"), (3, "Nobody would notice if I was gone")]


def _back(when_days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=when_days)


def add_history(c, sessions) -> None:
    """Call after sign-up and consent, before today's check-in. `c` is a signed-in TestClient; `sessions` a sessionmaker for the same database."""
    r = c.post("/api/checkin", json={"answers": dd.MEDIUM.answers})
    assert r.status_code == 201, r.text
    with sessions() as s:
        s.get(CheckIn, r.json()["id"]).created_at = _back(OLDER_CHECKIN_DAYS)
        s.commit()
    for days, text in WORRYING:
        m = c.post("/api/messages", json={"text": text, "conversation_id": DEMO_CHAT})
        assert m.status_code == 201, m.text
        with sessions() as s:
            s.get(Message, m.json()["id"]).created_at = _back(days)
            s.scalar(select(Prediction).where(Prediction.message_id == m.json()["id"])).created_at = _back(days)
            s.commit()
