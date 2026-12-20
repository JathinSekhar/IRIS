"""Behaviour over time: is a student getting worse, steady or better? Rules only, from data IRIS already trusts.

* Check-ins: the latest completed check-in against the one before (PHQ-9, GAD-7, and the C-SSRS safety floor).
* Messages: days with a medium-or-high rated message in the last 14 days against the 14 days before (a burst in one evening counts once).

A better trend is information only: it never lowers a priority. The AI never decides any of this.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import httpx

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import CheckIn, Message, Prediction
from ..schemas import AiNote, TrendCheckin, TrendOut, TrendWeek, TrendWeekMessage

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
        select(Message.id, Message.text, Message.created_at, Prediction.urgency).join(Prediction, Prediction.message_id == Message.id)
        .where(Message.user_id == user_id, Message.created_at > since)
    ).all()

    reasons: list[str] = []
    worse = better = False
    checkin_worse = False

    if len(done) >= 2:
        prev, last = done[-2], done[-1]
        when = _day(_aware(prev.created_at))
        for scale, label in (("phq9", "PHQ-9"), ("gad7", "GAD-7")):
            a, b = _score(prev, scale), _score(last, scale)
            if a is None or b is None:
                continue
            if b - a >= SCORE_RISE:
                worse = checkin_worse = True
                reasons.append(f"{label} went from {a} to {b} since the check-in on {when}")
            elif a - b >= SCORE_RISE:
                better = True
                reasons.append(f"{label} went down from {a} to {b} since the check-in on {when}")
        if _FLOOR[_floor(last)] > _FLOOR[_floor(prev)]:
            worse = checkin_worse = True
            reasons.append(f"The safety screen went from {_floor(prev)} to {_floor(last)} since the check-in on {when}")

    cut = now - timedelta(days=WINDOW_DAYS)
    worrying = sorted((r for r in rated if r.urgency in ("medium", "high")), key=lambda r: _aware(r.created_at))
    concerning = [_aware(r.created_at) for r in worrying]
    recent = len({at.date() for at in concerning if at > cut})
    before = len({at.date() for at in concerning if at <= cut})
    message_worse = recent >= MIN_RECENT and recent > before
    if message_worse:
        worse = True
        reasons.append(f"Worrying messages on {recent} days in the last 2 weeks, up from {before}")
    highs = sum(1 for r in rated if r.urgency == "high" and _aware(r.created_at) > cut)
    if highs:
        reasons.append(f"{highs} high-priority message{'s' if highs > 1 else ''} in the last 2 weeks")

    weeks = []
    for i in range(4):
        start, end = now - timedelta(days=7 * (4 - i)), now - timedelta(days=7 * (3 - i))
        weeks.append(TrendWeek(start=start, end=end, messages=[
            TrendWeekMessage(id=r.id, text=r.text, created_at=_aware(r.created_at), priority=r.urgency)
            for r in worrying if start < _aware(r.created_at) <= end]))
    weekly = [len(w.messages) for w in weeks]

    if worse:
        status = "worse"
    elif len(done) < 2 and len(rated) < 3:
        status = "unknown"
    elif better:
        status = "better"
    else:
        status = "steady"

    summary = _summary(done[-1] if done else None, status, checkin_worse, message_worse, recent)
    points = [TrendCheckin(created_at=_aware(c.created_at), phq9=_score(c, "phq9"), gad7=_score(c, "gad7"), risk=c.baseline_risk) for c in done[-6:]]
    return TrendOut(status=status, reasons=reasons, checkins=points, weekly=weekly, message_worse=message_worse, summary=summary, weeks=weeks)


def _summary(last: CheckIn | None, status: str, checkin_worse: bool, message_worse: bool, recent_days: int) -> str:
    """Where the student is now, in plain words, from the same rules as the status. Shown to reviewers and doctors only."""
    if last is None:
        now = "No completed check-in yet."
    else:
        floor = _floor(last)
        now = f"{last.baseline_risk.capitalize()} risk at the latest check-in on {_day(_aware(last.created_at))}" + (f", safety screen {floor}." if floor != "none" else ".")
    where = " and ".join(w for w, on in (("check-ins", checkin_worse), ("chats", message_worse)) if on)
    change = {
        "worse": f"Getting worse over the last 2 weeks in {where}.",
        "better": "Scores have improved. This is information only: the priority stays as the rules set it.",
        "steady": "No big change in the last 2 weeks.",
        "unknown": "Not enough check-ins or messages yet to see a trend.",
    }[status]
    days = f"Worrying messages on {recent_days} day{'s' if recent_days != 1 else ''} in the last 2 weeks." if recent_days else "No worrying messages in the last 2 weeks."
    return f"{now} {change} {days}"


# ---- AI notes: on request only, a guess shown beside the rules, never a decision ---------------------------------------------------------------
AI_NOTES_DISCLOSURE = "AI notes. They can be wrong: check the messages."
AI_NOTES_PROMPT = (
    "You help a trained reviewer at a student mental-health service. Read the student's messages and list, in English, the worries they mention "
    "(for example exams, family, money, sleep, loneliness) and any warning signs (for example hopelessness, pulling away from people, not sleeping). "
    "Use short labels of one to three words. Count how many messages mention each. Do not diagnose, give advice or guess beyond the text. "
    'Answer with JSON only: {"worries": [{"label": "...", "count": 1}], "warning_signs": [{"label": "...", "count": 1}]}'
)


def recent_texts(db: Session, user_id: uuid.UUID, limit: int = 20) -> list[str]:
    rows = db.scalars(select(Message.text).where(Message.user_id == user_id).order_by(Message.created_at.desc()).limit(limit)).all()
    return list(reversed(rows))


def _notes(items) -> list[AiNote]:
    out = []
    for it in items if isinstance(items, list) else []:
        label, count = (it.get("label"), it.get("count")) if isinstance(it, dict) else (None, None)
        if isinstance(label, str) and 0 < len(label.strip()) <= 40 and isinstance(count, int) and count > 0:
            out.append(AiNote(label=label.strip(), count=count))
    return out[:8]


def ai_notes(texts: list[str]) -> tuple[list[AiNote], list[AiNote]] | None:
    """(worries, warning signs) from the message text alone, or None when the AI is off, fails, or finds nothing usable."""
    if not (settings.llm_enabled and settings.groq_api_key and texts):
        return None
    numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(texts))
    try:
        r = httpx.post(
            f"{settings.groq_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
            json={"model": settings.groq_model, "temperature": 0.2, "max_tokens": 600, "reasoning_effort": "low",
                  "messages": [{"role": "system", "content": AI_NOTES_PROMPT}, {"role": "user", "content": numbered}]},
            timeout=max(settings.llm_timeout_seconds, 12.0),
        )
        r.raise_for_status()
        raw = (r.json()["choices"][0]["message"]["content"] or "").strip()
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except Exception:                                                    # noqa: BLE001 - any failure means "no AI notes"
        return None
    worries, signs = _notes(data.get("worries")), _notes(data.get("warning_signs"))
    return (worries, signs) if (worries or signs) else None


# ---- AI note on one message: on request only, beside the student's own words, never a decision -----------------------------------------------
AI_NOTE_DISCLOSURE = "AI note. It can be wrong: check the message."
AI_NOTE_PROMPT = (
    "You help a trained reviewer at a student mental-health service. In one or two short sentences in English, say what the LAST message is about "
    "and any warning sign it shows (for example hopelessness, feeling a burden, thoughts of not being here). Earlier messages are context only. "
    "Write it directly, for example \"Says nobody would notice if he were gone. Possible hopelessness.\" Do not diagnose, give advice, rate risk or guess beyond the text. Answer with JSON only: {\"note\": \"...\"}"
)


def ai_message_note(text: str, before: list[str]) -> str | None:
    """A short note on one message, or None when the AI is off, fails, or answers with nothing usable."""
    if not (settings.llm_enabled and settings.groq_api_key and text):
        return None
    context = "".join(f"Earlier: {t}\n" for t in before[-3:])
    try:
        r = httpx.post(
            f"{settings.groq_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
            json={"model": settings.groq_model, "temperature": 0.2, "max_tokens": 300, "reasoning_effort": "low",
                  "messages": [{"role": "system", "content": AI_NOTE_PROMPT}, {"role": "user", "content": f"{context}Last message: {text}"}]},
            timeout=max(settings.llm_timeout_seconds, 12.0),
        )
        r.raise_for_status()
        raw = (r.json()["choices"][0]["message"]["content"] or "").strip()
        note = json.loads(raw[raw.index("{"): raw.rindex("}") + 1]).get("note")
    except Exception:                                                    # noqa: BLE001 - any failure means "no AI note"
        return None
    return note.strip()[:400] if isinstance(note, str) and note.strip() else None
