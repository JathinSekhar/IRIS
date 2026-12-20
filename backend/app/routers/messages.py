from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import get_current_user, user_out
from ..models import CheckIn, Message, Prediction, User
from ..schemas import CHAT_ID, ConversationOut, FeedbackIn, MessageIn, MessageOut, SupportReplyOut
from ..services import companion, triage

router = APIRouter(prefix="/api/messages", tags=["messages"])


def _out(m: Message) -> MessageOut:
    p = m.prediction
    cs = triage.care_status(p.status, p.first_opened_at)
    return MessageOut(id=m.id, conversation_id=m.conversation_id, text=m.text, created_at=m.created_at, reply=SupportReplyOut(**p.reply), care_status=cs,
                      status_text=triage.support.status_line(cs, p.message_urgent), can_rate=can_rate(m), helpful=m.helpful)


def can_rate(m: Message) -> bool:
    """Only an ordinary reply that offered suggestions or a conversational line. Never a worrying or urgent message: those already offer
    helplines and a doctor directly, and must not ask the person to rate them."""
    p = m.prediction
    reply = p.reply or {}
    if reply.get("helplines"):                     # anything flagged (a rule, or a medium/high check-in floor) gets helplines and a doctor, not a rating
        return False
    return p.rule_level == "none" and not p.message_urgent and reply.get("layout") == "tips" and bool(reply.get("self_help") or reply.get("companion"))


@router.post("", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def send(body: MessageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MessageOut:
    """Store the message, let the safety layers decide a provisional priority, queue it for a person, and return a supportive reply.

    Nothing here ever tells the person they are safe, and the response never contains a score or an urgency label.
    """
    if not user_out(db, user).consent_accepted:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Consent is required before you can write to IRIS.")
    if len(body.text) > settings.message_max_chars:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That message is too long.")
    since = datetime.now(timezone.utc) - timedelta(minutes=1)
    recent = db.scalar(select(func.count()).select_from(Message).where(Message.user_id == user.id, Message.created_at > since))
    if recent >= settings.message_rate_limit_per_minute:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "You are sending messages very quickly. Please wait a moment.")

    latest = db.scalar(
        select(CheckIn).where(CheckIn.user_id == user.id, CheckIn.skipped.is_(False)).order_by(CheckIn.created_at.desc(), CheckIn.id.desc())
    )
    floor, known = triage.baseline_floor(latest.scores if latest else None)
    result, plan = triage.run(body.text, floor)
    rules_found = result.rule_level                                    # stored as is: the reviewer must see what the rules really found
    reply_json = {**triage.reply_json(plan), "companion": None}
    if companion.eligible(result, floor):
        earlier = db.scalars(select(Message).where(Message.user_id == user.id, _in_chat(body.conversation_id))
                             .order_by(Message.id.desc()).limit(companion.HISTORY_TURNS)).all()
        history = [(m.text, (m.prediction.reply or {}).get("companion")) for m in reversed(earlier) if m.prediction]
        said, worried = companion.reply(body.text, history)
        if worried:                                                    # the model's words point to risk the rules missed: flag it, never show them
            result, plan = triage.flag_for_review(body.text, result, companion.GUARD_REASON)
            reply_json = {**triage.reply_json(plan), "companion": None}
        elif said:
            reply_json["companion"] = said

    msg = Message(user_id=user.id, text=body.text, conversation_id=body.conversation_id)
    msg.prediction = Prediction(
        model_version=triage.MODEL_VERSION, policy_version=triage.POLICY_VERSION,
        rule_level=rules_found, rule_hits=_hits(result.reasons), baseline_floor=floor, baseline_known=known,
        checkin_id=latest.id if latest else None, probabilities=None, model_urgency=result.model_urgency,
        initial_urgency=result.urgency, urgency=result.urgency, message_urgent=result.message_urgent, route=result.route, needs_human=True,
        risk_score=result.risk_score, reasons=list(result.reasons), reply=reply_json,
        reviewer_note=plan.reviewer_note, status=triage.PENDING,
    )
    db.add(msg)
    db.commit()
    if result.message_urgent:
        from ..services import consult

        consult.make_offer(db, user.id, "urgent_message", message_id=msg.id)
    from ..services import consult

    consult.offer_for_trend(db, user.id)
    return _out(msg)


def _hits(reasons: tuple[str, ...]) -> list[str]:
    """Rule names, parsed from the 'rule layer: <level> (a, b)' reason so reviewers can see which pattern fired."""
    for r in reasons:
        if r.startswith("rule layer:") and "(" in r:
            return [h.strip() for h in r[r.index("(") + 1 : r.rindex(")")].split(",")]
    return []


@router.get("", response_model=list[MessageOut])
def history(limit: int = Query(100, ge=1, le=200), conversation: str | None = Query(None, max_length=36),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[MessageOut]:
    """The signed-in person's own messages, oldest first: one chat when `conversation` is given ("earlier" = before chats existed), else all.
    Nobody else's messages are ever returned."""
    q = select(Message).where(Message.user_id == user.id)
    if conversation is not None:
        q = q.where(_in_chat(_chat_id(conversation)))
    rows = db.scalars(q.order_by(Message.id.desc()).limit(limit)).all()
    return [_out(m) for m in reversed(rows)]


EARLIER = "earlier"


def _chat_id(value: str) -> str | None:
    """A chat id from the URL: a UUID, or "earlier" for messages sent before chats existed. Anything else is refused."""
    import re

    if value == EARLIER:
        return None
    if not re.match(CHAT_ID, value):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown chat.")
    return value


def _in_chat(conversation_id: str | None):
    return Message.conversation_id.is_(None) if conversation_id is None else Message.conversation_id == conversation_id


@router.get("/conversations", response_model=list[ConversationOut])
def conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[ConversationOut]:
    """The person's own chats for "Past chats", newest first: title = the start of the first message."""
    rows = db.execute(select(Message.conversation_id, func.min(Message.id), func.min(Message.created_at), func.max(Message.created_at), func.count())
                      .where(Message.user_id == user.id).group_by(Message.conversation_id)).all()
    firsts = dict(db.execute(select(Message.id, Message.text).where(Message.id.in_([r[1] for r in rows]))).all()) if rows else {}
    out = []
    for cid, first_id, started, last, n in rows:
        text = " ".join(firsts.get(first_id, "").split())
        out.append(ConversationOut(id=cid or EARLIER, title=(text[:60] + "…") if len(text) > 60 else text, started_at=started, last_at=last, count=n))
    return sorted(out, key=lambda c: c.last_at, reverse=True)


@router.post("/{message_id}/feedback", response_model=MessageOut)
def feedback(message_id: int, body: FeedbackIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> MessageOut:
    """'Did this help?' on an ordinary reply. 'Not really' offers a doctor (the person still chooses; nothing is shared until they say yes)."""
    m = db.get(Message, message_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    if not can_rate(m):
        raise HTTPException(status.HTTP_409_CONFLICT, "This reply cannot be rated.")
    m.helpful = body.helpful
    db.commit()
    if body.helpful is False:
        from ..services import consult

        consult.make_offer(db, user.id, "self_help", message_id=m.id)
    return _out(m)
