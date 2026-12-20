import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, select
from sqlalchemy.orm import Session, joinedload

from ..db import get_db
from ..deps import age_on, require_reviewer
from ..models import AuditLog, CheckIn, Message, Prediction, Review, User
from ..schemas import (
    AiNoteOut, AiNotesOut, ChatTurnOut, EscalateIn, ReviewEventOut, ReviewerCheckinOut, ReviewerCheckinSummary, ReviewerMessageOut, ReviewerMessageSummary, ReviewerStudentRow, ReviewIn,
    StudentMessageOut, StudentRecordOut, SupportReplyOut, ThreadMessageOut, UrgentAlertsOut,
)
from ..services import trend, triage

from iris_ml import URGENCY_INDEX, support  # noqa: E402  (importable once services.triage has put ml/ on the path)

router = APIRouter(prefix="/api/reviewer", tags=["reviewer"])

_RISK_ORDER = case(
    (CheckIn.escalated.is_(True), 0),
    (CheckIn.baseline_risk == "high", 1),
    (CheckIn.baseline_risk == "medium", 2),
    (CheckIn.baseline_risk == "low", 3),
    else_=4,
)


def _summary(c: CheckIn, worse: bool = False) -> ReviewerCheckinSummary:
    """Only what is needed to triage the queue. No answers, free text, contact details or scores."""
    return ReviewerCheckinSummary(
        id=c.id,
        user_name=c.user.full_name,
        created_at=c.created_at,
        baseline_risk=c.baseline_risk,
        safety_flag=c.safety_flag,
        escalated=c.escalated,
        worse=worse,
    )


def _detail(db: Session, c: CheckIn) -> ReviewerCheckinOut:
    u = c.user
    return ReviewerCheckinOut(
        id=c.id,
        user_id=str(u.id),
        user_name=u.full_name,
        user_email=u.email,
        created_at=_aware(c.created_at),
        skipped=c.skipped,
        baseline_risk=c.baseline_risk,
        safety_flag=c.safety_flag,
        escalated=c.escalated,
        scores=c.scores,
        answers=c.answers,
        free_text=c.free_text,
        is_minor=age_on(u.date_of_birth) < 18,
        emergency_contact=u.emergency_contact,
        date_of_birth=u.date_of_birth,
        trend=trend.compute(db, u.id),
    )


@router.get("/checkins", response_model=list[ReviewerCheckinSummary])
def list_checkins(
    limit: int = Query(50, ge=1, le=200),
    reviewer: User = Depends(require_reviewer),
    db: Session = Depends(get_db),
) -> list[ReviewerCheckinSummary]:
    rows = db.scalars(
        select(CheckIn)
        .options(joinedload(CheckIn.user))
        .where(CheckIn.skipped.is_(False))
        .order_by(_RISK_ORDER, CheckIn.created_at.desc())
        .limit(limit)
    ).all()
    db.add(AuditLog(actor_id=reviewer.id, action="list_queue", target_type="checkin", target_id=f"{len(rows)} rows"))
    db.commit()
    # shortcut: one trend query per student on the page, fine at prototype size; precompute if the queue grows large
    worse = {uid: trend.compute(db, uid).status == "worse" for uid in {c.user_id for c in rows}}
    rank = {"high": 1, "medium": 2, "low": 3}
    rows = sorted(rows, key=lambda c: (0 if c.escalated else rank.get(c.baseline_risk, 4), not worse[c.user_id]))   # stable: keeps newest-first
    return [_summary(c, worse[c.user_id]) for c in rows]


@router.get("/checkins/{checkin_id}", response_model=ReviewerCheckinOut)
def get_checkin(
    checkin_id: int, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)
) -> ReviewerCheckinOut:
    """Full clinical record. Every call is written to the audit log with the check-in and the person it belongs to."""
    row = db.scalar(select(CheckIn).options(joinedload(CheckIn.user)).where(CheckIn.id == checkin_id))
    if row is None:
        raise HTTPException(404, "Check-in not found")
    db.add(AuditLog(actor_id=reviewer.id, action="view_checkin", target_type="checkin", target_id=str(checkin_id)))
    db.commit()
    return _detail(db, row)


def ai_notes_out(db: Session, viewer: User, user_id) -> AiNotesOut:
    """Shared by reviewers and doctors: audited, message text only, and a failure is just 'not available'."""
    db.add(AuditLog(actor_id=viewer.id, action="ai_notes", target_type="user", target_id=str(user_id)))
    db.commit()
    got = trend.ai_notes(trend.recent_texts(db, user_id))
    if got is None:
        return AiNotesOut(available=False, disclosure=trend.AI_NOTES_DISCLOSURE)
    return AiNotesOut(available=True, worries=got[0], warning_signs=got[1], disclosure=trend.AI_NOTES_DISCLOSURE)


@router.post("/checkins/{checkin_id}/ai-notes", response_model=AiNotesOut)
def checkin_ai_notes(checkin_id: int, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> AiNotesOut:
    row = db.get(CheckIn, checkin_id)
    if row is None:
        raise HTTPException(404, "Check-in not found")
    return ai_notes_out(db, reviewer, row.user_id)


# --- messages (the chat): the human review queue ------------------------------------------------------------------------------------------------

_PRIORITY_ORDER = case((Prediction.urgency == "high", 0), (Prediction.urgency == "medium", 1), else_=2)
_PENDING_FIRST = case((Prediction.status == triage.PENDING, 0), else_=1)


def _message_summary(m: Message) -> ReviewerMessageSummary:
    p = m.prediction
    return ReviewerMessageSummary(
        id=m.id, user_name=m.user.full_name, created_at=_aware(m.created_at), priority=p.urgency, status=p.status,
        rule_flagged=p.rule_level != "none", reviewer_raised=any(r.kind == "escalation" for r in m.reviews), baseline_floor=p.baseline_floor,
        opened=p.first_opened_at is not None, urgent=p.message_urgent,
    )


def _message_detail(db: Session, m: Message) -> ReviewerMessageOut:
    p, u = m.prediction, m.user
    checkin = db.get(CheckIn, p.checkin_id) if p.checkin_id else None
    return ReviewerMessageOut(
        id=m.id, user_id=str(u.id), user_name=u.full_name, user_email=u.email, text=m.text, created_at=_aware(m.created_at),
        priority=p.urgency, initial_priority=p.initial_urgency, status=p.status, rule_level=p.rule_level, rule_hits=list(p.rule_hits or []),
        baseline_floor=p.baseline_floor, baseline_known=p.baseline_known, baseline_risk=checkin.baseline_risk if checkin else None,
        checkin_id=p.checkin_id, reasons=list(p.reasons or []), reviewer_note=p.reviewer_note, model_version=p.model_version,
        policy_version=p.policy_version, reply_shown=SupportReplyOut(**p.reply),
        history=[ReviewEventOut(id=r.id, kind=r.kind, from_urgency=r.from_urgency, to_urgency=r.to_urgency, notes=r.notes,
                                reviewer_name=r.reviewer_name, created_at=r.created_at) for r in m.reviews],
        conversation=[ChatTurnOut(id=t.id, text=t.text, created_at=_aware(t.created_at), priority=t.prediction.urgency if t.prediction else "unknown",
                                  reply=" ".join(x for x in ((t.prediction.reply or {}).get("intro"), (t.prediction.reply or {}).get("listening")) if x) if t.prediction else "")
                      for t in _chat(db, m)],
    )


def _chat(db: Session, m: Message) -> list[Message]:
    """The chat a message belongs to, oldest first. A message from before chats existed stands alone."""
    if not m.conversation_id:
        return [m]
    # shortcut: the newest 50 turns of the chat, enough for context; page it if chats get much longer
    rows = db.scalars(select(Message).options(joinedload(Message.prediction))
                      .where(Message.user_id == m.user_id, Message.conversation_id == m.conversation_id)
                      .order_by(Message.created_at.desc(), Message.id.desc()).limit(50)).unique().all()
    return list(reversed(rows))


def _load(db: Session, message_id: int) -> Message:
    m = db.scalar(select(Message).options(joinedload(Message.user), joinedload(Message.prediction), joinedload(Message.reviews)).where(Message.id == message_id))
    if m is None or m.prediction is None:
        raise HTTPException(404, "Message not found")
    return m


@router.get("/alerts", response_model=UrgentAlertsOut)
def alerts(reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> UrgentAlertsOut:
    """How many urgent messages are waiting, for an instant banner. Counts only (no names or text), so it is not audited and can be polled every few seconds."""
    rows = db.execute(
        select(Prediction.id, Prediction.message_id, Prediction.first_opened_at, Message.created_at)
        .join(Message, Message.id == Prediction.message_id)
        .where(Prediction.message_urgent.is_(True), Prediction.status == triage.PENDING).order_by(Message.created_at.asc())
    ).all()
    unopened = [r for r in rows if r.first_opened_at is None]
    now = datetime.now(timezone.utc)
    oldest = None
    if unopened:
        c = unopened[0].created_at
        oldest = max(0, int((now - (c if c.tzinfo else c.replace(tzinfo=timezone.utc))).total_seconds()))
    from sqlalchemy import func

    from ..models import ConsultCase
    from ..services import consult

    waiting = db.scalar(select(func.count()).select_from(ConsultCase).where(ConsultCase.state == consult.OPEN, ConsultCase.urgent.is_(True))) or 0
    open_cases = db.scalars(select(ConsultCase).where(ConsultCase.state == consult.OPEN)).all()
    overdue = sum(1 for c in open_cases if consult.waiting_long(c))
    return UrgentAlertsOut(urgent_waiting=len(rows), urgent_unopened=len(unopened), oldest_unopened_seconds=oldest,
                           latest_urgent_id=max((r.message_id for r in rows), default=None), doctor_requests_waiting=waiting,
                           doctor_requests_overdue=overdue)


@router.get("/messages", response_model=list[ReviewerMessageSummary])
def list_messages(limit: int = Query(100, ge=1, le=300), reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    """Every message waits here for a person. Order: not yet reviewed first, then highest priority, then highest score, then oldest."""
    rows = db.scalars(
        select(Message).join(Prediction).options(joinedload(Message.user), joinedload(Message.prediction), joinedload(Message.reviews))
        .order_by(_PENDING_FIRST, _PRIORITY_ORDER, Prediction.risk_score.desc(), Message.created_at.asc()).limit(limit)
    ).unique().all()
    db.add(AuditLog(actor_id=reviewer.id, action="list_message_queue", target_type="message", target_id=f"{len(rows)} rows"))
    db.commit()
    return [_message_summary(m) for m in rows]


@router.get("/messages/{message_id}", response_model=ReviewerMessageOut)
def get_message(message_id: int, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> ReviewerMessageOut:
    """The full message with what the safety layers decided and why. Every call is written to the audit log."""
    m = _load(db, message_id)
    if m.prediction.first_opened_at is None:
        m.prediction.first_opened_at = datetime.now(timezone.utc)      # the person's status line changes to "a person is reading this now"
    db.add(AuditLog(actor_id=reviewer.id, action="view_message", target_type="message", target_id=str(message_id)))
    db.commit()
    return _message_detail(db, m)


@router.post("/messages/{message_id}/escalate", response_model=ReviewerMessageOut)
def escalate_message(message_id: int, body: EscalateIn, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> ReviewerMessageOut:
    """A reviewer raises a case to Medium or High (warning signs, a contradiction, or doubt). It can only raise, and it needs a reason."""
    m = _load(db, message_id)
    p = m.prediction
    if p.status != triage.PENDING:
        raise HTTPException(409, "This message has already been reviewed.")
    try:
        reason = support.validate_escalation(p.urgency, body.to, body.reason)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    before = p.urgency
    p.urgency = body.to
    p.route = "human_reviewer"
    p.risk_score = max(p.risk_score, float(URGENCY_INDEX[body.to]))
    p.reasons = list(p.reasons or []) + [support.ESCALATION_TEMPLATE.format(to=body.to, reason=reason)]
    if body.to == "high":
        p.message_urgent = True                                           # a reviewer who reads it and judges it High has made it urgent
    p.reviewer_note = triage.reviewer_note(p.urgency, p.risk_score, p.reasons, p.rule_level, p.baseline_floor, p.message_urgent)
    m.reviews.append(Review(reviewer_id=reviewer.id, reviewer_name=reviewer.full_name, kind="escalation", from_urgency=before, to_urgency=body.to, notes=reason))
    db.add(AuditLog(actor_id=reviewer.id, action="escalate_message", target_type="message", target_id=str(message_id)))
    db.commit()
    return _message_detail(db, m)


@router.post("/messages/{message_id}/review", response_model=ReviewerMessageOut)
def review_message(message_id: int, body: ReviewIn, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> ReviewerMessageOut:
    """The reviewer's own judgement. This, and nothing automatic, is what moves a case out of the pending state."""
    m = _load(db, message_id)
    p = m.prediction
    if p.status != triage.PENDING:
        raise HTTPException(409, "This message has already been reviewed.")
    m.reviews.append(Review(reviewer_id=reviewer.id, reviewer_name=reviewer.full_name, kind="judgement", from_urgency=p.urgency, to_urgency=body.urgency, notes=body.notes.strip()))
    p.status = triage.REVIEWED
    db.add(AuditLog(actor_id=reviewer.id, action="review_message", target_type="message", target_id=str(message_id)))
    db.commit()
    return _message_detail(db, m)


@router.get("/consults/{case_id}/messages", response_model=list[ThreadMessageOut])
def consult_thread(case_id: int, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> list[ThreadMessageOut]:
    """A reviewer can read a doctor conversation on request (for example after a complaint). Every read is written to the audit log."""
    from ..models import ConsultCase
    from ..services import consult

    if db.get(ConsultCase, case_id) is None:
        raise HTTPException(404, "Case not found")
    db.add(AuditLog(actor_id=reviewer.id, action="view_consult_thread", target_type="consult", target_id=str(case_id)))
    db.commit()
    return [ThreadMessageOut(id=m.id, sender_role=m.sender_role, mine=False, text=m.text, created_at=m.created_at, urgent=m.urgent)
            for m in consult.thread(db, case_id)]


@router.get("/consults/{case_id}/note")
def consult_note(case_id: int, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> dict:
    """The doctor's session form for a case, on request. Every read is written to the audit log."""
    from ..models import SessionNote

    n = db.get(SessionNote, case_id)
    if n is None:
        raise HTTPException(404, "There is no session note for this case")
    db.add(AuditLog(actor_id=reviewer.id, action="view_session_note", target_type="consult", target_id=str(case_id)))
    db.commit()
    return {"case_id": n.case_id, "mode": n.mode, "concerns": n.concerns, "observations": n.observations, "ideation": n.ideation, "plan": n.plan,
            "intent": n.intent, "means_access": n.means_access, "previous_attempt": n.previous_attempt, "protective_factors": n.protective_factors,
            "risk_level": n.risk_level, "safety_plan": n.safety_plan, "safety_plan_copy_given": n.safety_plan_copy_given, "impression": n.impression,
            "actions_taken": n.actions_taken, "follow_up": n.follow_up, "follow_up_date": n.follow_up_date, "referral": n.referral,
            "emergency_services_contacted": n.emergency_services_contacted, "created_at": n.created_at}


@router.post("/messages/{message_id}/ai-note", response_model=AiNoteOut)
def message_ai_note(message_id: int, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> AiNoteOut:
    """A short AI note on one message, made only when a reviewer asks. Audited; it never changes the priority."""
    m = _load(db, message_id)
    db.add(AuditLog(actor_id=reviewer.id, action="ai_note", target_type="message", target_id=str(message_id)))
    db.commit()
    before = [t.text for t in _chat(db, m) if t.id != m.id and t.created_at <= m.created_at]
    note = trend.ai_message_note(m.text, before)
    return AiNoteOut(available=note is not None, note=note, disclosure=trend.AI_NOTE_DISCLOSURE)


@router.post("/messages/{message_id}/offer-doctor")
def offer_doctor(message_id: int, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> dict:
    """Suggest a doctor to the person who wrote this message. Only an offer: the person decides, and nothing is shared unless they say yes."""
    from ..services import consult

    m = db.get(Message, message_id)
    if m is None:
        raise HTTPException(404, "Message not found")
    if consult.live_case(db, m.user_id) is not None:
        raise HTTPException(409, "This person already has a doctor request.")
    o = consult.make_offer(db, m.user_id, "reviewer", message_id=m.id, created_by=reviewer.id)
    return {"offered": o is not None, "reason": o.reason if o else None}


# --- students: one row per person, everything about them on one page ---------------------------------------------------------------------------

_RANK = {"high": 0, "medium": 1, "low": 2, "unknown": 3}


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)      # SQLite drops the zone


def _student_row(db: Session, u: User, checkins: list[CheckIn], messages: list[Message], marks: dict) -> ReviewerStudentRow:
    """Priority is the highest of the latest check-in and any message still waiting: nothing here ever lowers what the rules set."""
    latest = checkins[0] if checkins else None
    levels = ["high" if latest.escalated else latest.baseline_risk] if latest else []
    waiting = [m for m in messages if m.prediction.status == triage.PENDING]
    levels += [m.prediction.urgency for m in waiting]
    priority = min(levels, key=lambda v: _RANK.get(v, 3), default="unknown")
    last = max([_aware(c.created_at) for c in checkins] + [_aware(m.created_at) for m in messages])
    mark = marks.get(u.id)
    reviewed = mark is not None and _aware(mark[0]) >= last
    return ReviewerStudentRow(
        user_id=str(u.id), full_name=u.full_name, priority=priority if priority in _RANK else "unknown",
        worse=trend.compute(db, u.id).status == "worse", waiting_messages=len(waiting),
        oldest_waiting_at=min((_aware(m.created_at) for m in waiting), default=None), last_activity_at=last,
        reviewed=reviewed, reviewed_at=_aware(mark[0]) if mark else None, reviewed_by=mark[1] if mark else None,
    )


def _marks(db: Session, user_ids: list) -> dict:
    """The latest "Done for now" per student, from the audit log: (when, reviewer name)."""
    rows = db.execute(
        select(AuditLog.target_id, AuditLog.created_at, User.full_name).join(User, User.id == AuditLog.actor_id, isouter=True)
        .where(AuditLog.action == "student_reviewed", AuditLog.target_id.in_([str(i) for i in user_ids])).order_by(AuditLog.created_at)
    ).all()
    return {uuid.UUID(r.target_id): (r.created_at, r.full_name) for r in rows}     # later rows win


def _activity(db: Session, user_ids: list) -> tuple[dict, dict]:
    cs, ms = {}, {}
    for c in db.scalars(select(CheckIn).where(CheckIn.user_id.in_(user_ids), CheckIn.skipped.is_(False)).order_by(CheckIn.created_at.desc())):
        cs.setdefault(c.user_id, []).append(c)
    for m in db.scalars(select(Message).join(Prediction).options(joinedload(Message.prediction))
                        .where(Message.user_id.in_(user_ids)).order_by(Message.created_at.desc())).unique():
        ms.setdefault(m.user_id, []).append(m)
    return cs, ms


@router.get("/students", response_model=list[ReviewerStudentRow])
def list_students(reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> list[ReviewerStudentRow]:
    """Everyone with a check-in or a message. Not yet "done for now" first, then highest priority, then getting worse, then most recent."""
    users = db.scalars(select(User).where(User.role == "user")).all()
    ids = [u.id for u in users]
    cs, ms = _activity(db, ids)
    marks = _marks(db, ids)
    # shortcut: one trend query per student, fine at prototype size; page or precompute if the student list grows large
    rows = [_student_row(db, u, cs.get(u.id, []), ms.get(u.id, []), marks) for u in users if u.id in cs or u.id in ms]
    rows.sort(key=lambda r: r.last_activity_at, reverse=True)
    rows.sort(key=lambda r: (r.reviewed, _RANK[r.priority], not r.worse))
    db.add(AuditLog(actor_id=reviewer.id, action="list_students", target_type="user", target_id=f"{len(rows)} rows"))
    db.commit()
    return rows


def _student(db: Session, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if u is None or u.role != "user":
        raise HTTPException(404, "Student not found")
    return u


@router.get("/students/{user_id}", response_model=StudentRecordOut)
def get_student(user_id: uuid.UUID, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> StudentRecordOut:
    """Everything about one student on one page. Every call is written to the audit log."""
    u = _student(db, user_id)
    cs, ms = _activity(db, [u.id])
    checkins, messages = cs.get(u.id, []), ms.get(u.id, [])
    if not checkins and not messages:
        raise HTTPException(404, "Nothing to review for this student yet")
    row = _student_row(db, u, checkins, messages, _marks(db, [u.id]))
    db.add(AuditLog(actor_id=reviewer.id, action="view_student", target_type="user", target_id=str(u.id)))
    db.commit()
    age = age_on(u.date_of_birth)
    return StudentRecordOut(
        **row.model_dump(), email=u.email, age=age, is_minor=age < 18, occupation=u.occupation, language=u.language,
        phone=u.phone, emergency_contact=u.emergency_contact, checkin=_detail(db, checkins[0]) if checkins else None,
        trend=trend.compute(db, u.id),
        messages=[StudentMessageOut(id=m.id, text=m.text, created_at=_aware(m.created_at), priority=m.prediction.urgency, status=m.prediction.status)
                  for m in messages[:10]],
    )


@router.post("/students/{user_id}/reviewed")
def mark_student_reviewed(user_id: uuid.UUID, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> dict:
    """"Done for now": the student stays in the list, lower down, until a new check-in or message brings them back to the top."""
    u = _student(db, user_id)
    db.add(AuditLog(actor_id=reviewer.id, action="student_reviewed", target_type="user", target_id=str(u.id)))
    db.commit()
    return {"reviewed": True}


@router.post("/students/{user_id}/offer-doctor")
def offer_doctor_to_student(user_id: uuid.UUID, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> dict:
    """Same as offering from a message: only an offer, the student decides."""
    from ..services import consult

    u = _student(db, user_id)
    if consult.live_case(db, u.id) is not None:
        raise HTTPException(409, "This person already has a doctor request.")
    o = consult.make_offer(db, u.id, "reviewer", created_by=reviewer.id)
    return {"offered": o is not None, "reason": o.reason if o else None}


@router.post("/students/{user_id}/ai-notes", response_model=AiNotesOut)
def student_ai_notes(user_id: uuid.UUID, reviewer: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> AiNotesOut:
    return ai_notes_out(db, reviewer, _student(db, user_id).id)
