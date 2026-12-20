from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, field_validator

from .services.questionnaire import Answer


def _has_number(v: str) -> str:
    """Both contact fields must hold a phone number someone could actually call or text (a high-risk case may need it)."""
    v = v.strip()
    if sum(c.isdigit() for c in v) < 7:
        raise ValueError("Enter a phone number with at least 7 digits.")
    return v


Phone = Annotated[str, Field(max_length=32), AfterValidator(_has_number)]
EmergencyContact = Annotated[str, Field(max_length=200), AfterValidator(_has_number)]


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    date_of_birth: date
    gender: str | None = Field(default=None, max_length=32)
    occupation: str | None = Field(default=None, max_length=32)
    language: str = Field(default="en", max_length=16)
    phone: Phone
    emergency_contact: EmergencyContact
    guardian_name: str | None = Field(default=None, max_length=120)
    guardian_email: EmailStr | None = None

    @field_validator("full_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class ProfileMeta(BaseModel):
    """Profile fields carried in Supabase `user_metadata`. Re-validated on the server, because the anon key is
    public and anyone can call Supabase sign-up directly with arbitrary metadata."""

    full_name: str = Field(min_length=1, max_length=120)
    date_of_birth: date
    gender: str | None = Field(default=None, max_length=32)
    occupation: str | None = Field(default=None, max_length=32)
    language: str = Field(default="en", max_length=16)
    phone: Phone
    emergency_contact: EmergencyContact
    guardian_name: str | None = Field(default=None, max_length=120)
    guardian_email: str | None = Field(default=None, max_length=254)


class RegisterOut(BaseModel):
    confirm_email: bool          # True when the project requires email confirmation before sign-in
    user: "UserOut | None" = None


class ForgotIn(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class ResetIn(BaseModel):
    access_token: str = Field(min_length=10, max_length=4096)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class CheckinStatus(BaseModel):
    state: Literal["none", "due", "ok"]
    last_completed_at: datetime | None = None
    next_due_at: datetime | None = None
    safety_flag: bool = False
    prompt: bool = False  # should the app send the user to the check-in now?


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    first_name: str
    role: str
    is_minor: bool
    guardian_consent_status: str | None
    consent_accepted: bool
    checkin: CheckinStatus


class ProfileOut(BaseModel):
    """The person's own details, shown on their profile page."""
    full_name: str
    email: str
    date_of_birth: date
    age: int
    gender: str | None
    occupation: str | None
    language: str
    phone: str | None
    emergency_contact: str | None
    is_minor: bool
    guardian_name: str | None
    guardian_email: str | None
    guardian_consent_status: str | None
    member_since: datetime
    consent_accepted_at: datetime | None


class ProfileIn(BaseModel):
    """What a person may change themselves. Email (sign-in) and date of birth (the under-18 guardian rules) are fixed here, and the role never is."""
    full_name: str = Field(min_length=1, max_length=120)
    gender: str | None = Field(default=None, max_length=32)
    occupation: str | None = Field(default=None, max_length=32)
    language: str = Field(default="en", min_length=2, max_length=16)
    phone: Phone
    emergency_contact: EmergencyContact

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Name is required")
        return v

    @field_validator("gender", "occupation")
    @classmethod
    def _blank_is_none(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v is not None else None


class ConsentIn(BaseModel):
    version: str


class CheckinIn(BaseModel):
    answers: dict[str, Answer] = {}
    skipped: bool = False


class CheckinOut(BaseModel):
    """What the end user gets back. Deliberately contains no scores or risk labels."""
    id: int
    skipped: bool
    safety_flag: bool
    show_crisis_resources: bool
    offer_doctor: bool = False                # a High check-in: the person is offered a doctor (they choose)
    created_at: datetime


class ReviewerCheckinSummary(BaseModel):
    """One row of the review queue: enough to triage, nothing more."""
    id: int
    user_name: str
    created_at: datetime
    baseline_risk: str
    safety_flag: bool
    escalated: bool
    worse: bool = False               # behaviour over time says getting worse


class ReviewerCheckinOut(BaseModel):
    id: int
    user_id: str
    user_name: str
    user_email: str
    created_at: datetime
    skipped: bool
    baseline_risk: str
    safety_flag: bool
    escalated: bool
    scores: dict
    answers: dict
    free_text: str | None
    is_minor: bool
    emergency_contact: str | None
    date_of_birth: date
    trend: "TrendOut"


RegisterOut.model_rebuild()


# --- messages (the chat) and the reviewer's view of them ---------------------------------------------------------------------------------

CHAT_ID = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    conversation_id: str | None = Field(default=None, pattern=CHAT_ID)    # the chat this message belongs to

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Write a message first")
        return v.strip()


class ReplyItem(BaseModel):
    title: str
    how: str


class HelplineOut(BaseModel):
    name: str
    detail: str
    number: str
    tel: str


class SupportReplyOut(BaseModel):
    """Everything the person may see. No urgency label, score, topic code or reason: a test enforces it."""

    layout: str = "tips"                      # how to present it (tips | celebrate | support | help_now); presentation only
    helplines: list[HelplineOut] = []         # tap-to-call cards; empty unless a safety layer fired
    intro: str
    listening: str
    self_help: list[ReplyItem]
    reach_out: list[str]
    crisis_lead: str
    crisis_lines: list[str]
    show_crisis_resources: bool
    emergency_footer: str
    closing: str
    a_person_may_reach_out: bool
    companion: str | None = None              # an AI-written conversational line, only for ordinary messages; replaces intro+listening when present


class DoctorMeOut(BaseModel):
    full_name: str
    specialty: str
    registration_number: str
    languages: list[str]
    on_duty: bool
    on_duty_changed_at: datetime | None = None


class DoctorAvailabilityIn(BaseModel):
    on_duty: bool


class ConsultRequestIn(BaseModel):
    share: bool                               # the person agreed to share recent messages and check-in answers with the doctor who accepts
    share_ai: bool = False                    # optional, separate: an AI tool may draft a short summary for the doctor
    offer_id: int | None = None               # set when the person is saying yes to an offer IRIS or a reviewer made


class DoctorOfferOut(BaseModel):
    """An offer of a doctor, shown to the person. It never says a doctor is coming: only that they can ask."""

    id: int
    reason: str
    title: str
    body: str


class ConsultHistoryOut(BaseModel):
    """One of the person's own doctor requests, for their history. Deliberately no session note, risk answers, urgency or reason:
    the clinical record and the triage flags are never shown to the person."""
    id: int
    state: str                                # open | accepted | in_session | closed | cancelled
    requested_at: datetime
    accepted_at: datetime | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    doctor_name: str | None = None            # only once a doctor has accepted
    doctor_specialty: str | None = None
    doctor_registration_number: str | None = None
    video_used: bool = False
    message_count: int = 0


class ConsultOut(BaseModel):
    id: int
    state: str                                # open | accepted | closed | cancelled
    status_text: str                          # the honest sentence for this state; never promises a doctor or a time before one accepts
    created_at: datetime
    doctor_name: str | None = None            # only once a doctor has accepted
    doctor_specialty: str | None = None
    doctor_registration_number: str | None = None   # shown to the person once a doctor has accepted, as the guidelines expect
    helplines: list[HelplineOut] = []         # always present, so the numbers are in front of them while they wait
    waiting_long: bool = False                # nobody has accepted within the team's goal: the page says so plainly


class OfferMessageOut(BaseModel):
    text: str
    created_at: datetime


class OfferCheckinOut(BaseModel):
    baseline_risk: str
    safety_flag: bool
    phq9: int | None = None
    gad7: int | None = None
    created_at: datetime


class OfferOut(BaseModel):
    """An open request as every on-duty doctor sees it BEFORE accepting. The person agreed to share with "the doctor who accepts", so this carries
    no message text, no scores and no summary: only what a doctor needs to decide whether to take it. The rest is shown after accepting."""

    case_id: int
    first_name: str
    age: int | None = None
    created_at: datetime
    source: str
    urgent: bool
    reason: str | None = None                 # why it is urgent: urgent_message | high_checkin | reviewer
    waiting_minutes: int = 0
    overdue: bool = False                     # waiting longer than the team's goal
    priority: str | None = None
    is_minor: bool = False
    recent_messages: list[OfferMessageOut]
    checkin: OfferCheckinOut | None = None


class ThreadMessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a message first.")
        return v


class ThreadMessageOut(BaseModel):
    id: int
    sender_role: str                          # user | doctor
    mine: bool                                # true when the signed-in person wrote it
    text: str
    created_at: datetime
    urgent: bool = False                      # only ever true in what a doctor or reviewer sees
    flag: str | None = None                   # worrying | urgent; only in what a doctor or reviewer sees


YesNo = Literal["yes", "no", "not_assessed"]


class SessionNoteIn(BaseModel):
    """The session form. Every risk question must be answered explicitly ('not assessed' is a valid answer; a blank is not)."""

    mode: Literal["chat", "video", "both"] = "chat"
    concerns: str = Field(min_length=3, max_length=3000)
    observations: str | None = Field(default=None, max_length=3000)
    ideation: YesNo
    plan: YesNo
    intent: YesNo
    means_access: YesNo
    previous_attempt: YesNo
    protective_factors: str = Field(min_length=3, max_length=2000)
    risk_level: Literal["low", "medium", "high"]
    safety_plan: Literal["not_needed", "created", "updated", "reviewed"]
    safety_plan_copy_given: bool = False
    impression: str | None = Field(default=None, max_length=2000)
    actions_taken: str = Field(min_length=3, max_length=3000)
    follow_up: str = Field(min_length=3, max_length=3000)
    follow_up_date: date | None = None
    referral: str | None = Field(default=None, max_length=1000)
    emergency_services_contacted: bool = False

    @field_validator("concerns", "actions_taken", "follow_up", "protective_factors")
    @classmethod
    def _text(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("This field is required.")
        return v

    @field_validator("follow_up_date")
    @classmethod
    def _not_past(cls, v: date | None) -> date | None:
        if v is not None and v < date.today():
            raise ValueError("The follow-up date cannot be in the past.")
        return v


class SessionNoteOut(SessionNoteIn):
    case_id: int
    doctor_name: str
    created_at: datetime


class SignalIn(BaseModel):
    kind: Literal["request", "accept", "decline", "end", "offer", "answer", "ice"]
    payload: dict | None = None

    @field_validator("payload")
    @classmethod
    def _small(cls, v: dict | None) -> dict | None:
        import json as _json

        if v is not None and len(_json.dumps(v)) > 20000:
            raise ValueError("That message is too large.")
        return v


class SignalOut(BaseModel):
    id: int
    sender_role: str
    kind: str
    payload: dict | None = None


class IceOut(BaseModel):
    ice_servers: list[dict]


class SummaryProfileOut(BaseModel):
    first_name: str
    age: int
    gender: str | None = None
    occupation: str | None = None
    language: str
    language_name: str | None = None
    is_minor: bool


class SummaryCheckinOut(BaseModel):
    created_at: datetime
    baseline_risk: str
    phq9: int | None = None
    phq9_band: str | None = None
    gad7: int | None = None
    gad7_band: str | None = None
    safety_flag: bool = False
    urgency_floor: str | None = None


class SummaryChatOut(BaseModel):
    count: int = 0
    concerning: int = 0
    explicit: int = 0
    topics: list[str] = []
    latest: str | None = None


class CaseSummaryOut(BaseModel):
    """What the doctor sees before starting. The bullets are built by plain rules from the profile, the check-in and the chat; the AI draft is separate,
    optional, needs the person's agreement, and is always shown as a draft to be checked against the messages."""

    profile: SummaryProfileOut
    checkin: SummaryCheckinOut | None = None
    bullets: list[str]
    narrative: str = ""                       # a short written profile from the check-in and the chat (rules, not AI)
    chat: SummaryChatOut = SummaryChatOut()
    recent_messages: list[OfferMessageOut]
    ai_allowed: bool
    ai_available: bool
    ai_pending: bool = False                  # a draft is being prepared; the page checks again in a few seconds
    ai_summary: str | None = None
    ai_summary_at: datetime | None = None
    ai_disclosure: str


class CaseDetailOut(BaseModel):
    """Who the doctor is speaking with, for an accepted case: the details the Indian telemedicine rules expect a doctor to hold, and whether the
    person is a minor (a consultation with a minor needs an identified adult family member)."""

    case_id: int
    state: str
    full_name: str
    age: int
    is_minor: bool
    guardian_name: str | None = None
    guardian_consent_status: str | None = None
    phone: str | None = None
    emergency_contact: str | None = None
    video_used: bool = False
    urgent: bool = False
    reason: str | None = None
    trend: "TrendOut | None" = None


class MyCaseOut(BaseModel):
    case_id: int
    first_name: str
    state: str
    urgent: bool = False
    reason: str | None = None
    accepted_at: datetime | None = None


class ConversationOut(BaseModel):
    """One of the person's own chats, for the "Past chats" list. The title is the start of its first message."""
    id: str                                   # the chat's id, or "earlier" for messages from before chats existed
    title: str
    started_at: datetime
    last_at: datetime
    count: int


class MessageOut(BaseModel):
    id: int
    conversation_id: str | None = None
    text: str
    created_at: datetime
    reply: SupportReplyOut
    care_status: str                          # waiting | being_read | reviewed: what is really true about whether a person has opened it
    status_text: str                          # the reviewed sentence for that state
    can_rate: bool = False                    # an ordinary reply with suggestions: "Did this help?" is shown
    helpful: bool | None = None               # the person's answer, if any


class FeedbackIn(BaseModel):
    helpful: bool


class ReviewerMessageSummary(BaseModel):
    """Triage the queue without opening anything: no message text."""

    id: int
    user_name: str
    created_at: datetime
    priority: Literal["low", "medium", "high"]
    status: str
    rule_flagged: bool
    reviewer_raised: bool
    baseline_floor: str
    opened: bool = False
    urgent: bool = False                      # the MESSAGE itself is urgent (not just a High floor from the check-in)


class UrgentAlertsOut(BaseModel):
    """Counts only, so it is safe to poll often: no names, no text."""

    urgent_waiting: int
    urgent_unopened: int
    oldest_unopened_seconds: int | None
    latest_urgent_id: int | None
    doctor_requests_waiting: int = 0          # urgent doctor requests that no doctor has accepted yet
    doctor_requests_overdue: int = 0          # any doctor request nobody has accepted within the team's goal


class ReviewEventOut(BaseModel):
    id: int
    kind: str
    from_urgency: str | None
    to_urgency: str
    notes: str
    reviewer_name: str
    created_at: datetime


class ChatTurnOut(BaseModel):
    """One turn of the chat around a message, for context: what the person wrote and the start of what IRIS replied."""
    id: int
    text: str
    created_at: datetime
    priority: str
    reply: str


class AiNoteOut(BaseModel):
    available: bool
    note: str | None = None
    disclosure: str


class ReviewerMessageOut(BaseModel):
    id: int
    user_id: str
    user_name: str
    user_email: str
    text: str
    created_at: datetime
    priority: Literal["low", "medium", "high"]
    initial_priority: str
    status: str
    rule_level: str
    rule_hits: list[str]
    baseline_floor: str
    baseline_known: bool
    baseline_risk: str | None
    checkin_id: int | None
    reasons: list[str]
    reviewer_note: str
    model_version: str
    policy_version: str
    reply_shown: SupportReplyOut
    history: list[ReviewEventOut]
    conversation: list[ChatTurnOut] = []    # the whole chat this message belongs to, oldest first


class EscalateIn(BaseModel):
    to: Literal["medium", "high"]
    reason: str = Field(min_length=3, max_length=500)


class ReviewIn(BaseModel):
    urgency: Literal["low", "medium", "high"]
    notes: str = Field(default="", max_length=2000)


class TrendCheckin(BaseModel):
    created_at: datetime
    phq9: int | None
    gad7: int | None
    risk: str


class TrendWeekMessage(BaseModel):
    id: int
    text: str
    created_at: datetime
    priority: str


class TrendWeek(BaseModel):
    start: datetime
    end: datetime
    messages: list[TrendWeekMessage]     # the medium + high messages this week's bar counts, oldest first


class TrendOut(BaseModel):
    """Behaviour over time, for reviewers and doctors only. Rules decide the status; nothing here is shown to the student."""
    status: Literal["worse", "steady", "better", "unknown"]
    reasons: list[str]
    checkins: list[TrendCheckin]      # completed check-ins, oldest first, at most 6
    weekly: list[int]                 # medium + high messages in each of the last 4 weeks, oldest first (a count of messages, for the bars)
    message_worse: bool
    summary: str = ""                 # where the student is now, in one or two plain sentences, written by rules
    weeks: list[TrendWeek] = []       # the same 4 weeks with their dates and the messages behind each bar



class AiNote(BaseModel):
    label: str
    count: int


class AiNotesOut(BaseModel):
    """Worries and warning signs an AI found in the student's recent messages. A guess, never a decision; not stored."""
    available: bool
    worries: list[AiNote] = []
    warning_signs: list[AiNote] = []
    disclosure: str


ReviewerCheckinOut.model_rebuild()
CaseDetailOut.model_rebuild()


# --- the student-first reviewer screen ------------------------------------------------------------------------------------------------------------

class ReviewerStudentRow(BaseModel):
    """One row per student in the reviewer queue. No message text, answers or contact details."""
    user_id: str
    full_name: str
    priority: Literal["low", "medium", "high", "unknown"]
    worse: bool
    waiting_messages: int
    oldest_waiting_at: datetime | None
    last_activity_at: datetime
    reviewed: bool                     # "Done for now" since the last check-in or message
    reviewed_at: datetime | None
    reviewed_by: str | None


class StudentMessageOut(BaseModel):
    id: int
    text: str
    created_at: datetime
    priority: str
    status: str


class StudentRecordOut(ReviewerStudentRow):
    email: str
    age: int
    is_minor: bool
    occupation: str | None
    language: str
    phone: str | None
    emergency_contact: str | None
    checkin: ReviewerCheckinOut | None   # the latest completed check-in
    trend: TrendOut
    messages: list[StudentMessageOut]    # newest first, at most 10
