export type Answer = number | string | number[]
export type Answers = Record<string, Answer>

export interface Option {
  value: number
  label: string
}
export interface Condition {
  question: string
  op: 'gt' | 'eq'
  value: number
}
export type QuestionType = 'text' | 'single' | 'multi' | 'frequency' | 'yesno'
export interface Question {
  id: string
  section: string
  type: QuestionType
  prompt: string
  stem: string | null
  options: Option[]
  show_if: Condition | null
}
export interface Section {
  id: string
  title: string
  description: string
}
export interface Questionnaire {
  version: string
  sections: Section[]
  questions: Question[]
}

export interface CheckinStatus {
  state: 'none' | 'due' | 'ok'
  last_completed_at: string | null
  next_due_at: string | null
  safety_flag: boolean
  prompt: boolean
}
export interface User {
  id: string
  email: string
  full_name: string
  first_name: string
  role: 'user' | 'reviewer' | 'doctor'
  is_minor: boolean
  guardian_consent_status: string | null
  consent_accepted: boolean
  checkin: CheckinStatus
}
export interface Profile {
  full_name: string
  email: string
  date_of_birth: string
  age: number
  gender: string | null
  occupation: string | null
  language: string
  phone: string | null
  emergency_contact: string | null
  is_minor: boolean
  guardian_name: string | null
  guardian_email: string | null
  guardian_consent_status: string | null
  member_since: string
  consent_accepted_at: string | null
}
/** One of the person's chats, for "Past chats". id "earlier" = messages from before chats existed. */
export interface Conversation {
  id: string
  title: string
  started_at: string
  last_at: string
  count: number
}
export interface ConsultHistory {
  id: number
  state: 'open' | 'accepted' | 'in_session' | 'closed' | 'cancelled'
  requested_at: string
  accepted_at: string | null
  started_at: string | null
  ended_at: string | null
  doctor_name: string | null
  doctor_specialty: string | null
  doctor_registration_number: string | null
  video_used: boolean
  message_count: number
}
export type ProfileInput = Pick<Profile, 'full_name' | 'gender' | 'occupation' | 'language' | 'phone' | 'emergency_contact'>
export interface CheckinResult {
  id: number
  skipped: boolean
  safety_flag: boolean
  show_crisis_resources: boolean
  offer_doctor: boolean
  created_at: string
}

export interface Scale {
  score: number
  max: number
  band: string
  answered: number
  complete: boolean
}
export interface ReviewerCheckinSummary {
  id: number
  user_name: string
  created_at: string
  baseline_risk: 'unknown' | 'low' | 'medium' | 'high'
  safety_flag: boolean
  escalated: boolean
  worse: boolean
}

export interface ReviewerCheckin {
  id: number
  user_id: string
  user_name: string
  user_email: string
  created_at: string
  skipped: boolean
  baseline_risk: 'unknown' | 'low' | 'medium' | 'high'
  safety_flag: boolean
  escalated: boolean
  scores: {
    phq9: Scale
    gad7: Scale
    safety: {
      flag: boolean
      tier: number
      tier_label: string
      escalate: boolean
      urgency_floor: 'none' | 'medium' | 'high'
    }
    functioning: number | null
    baseline_risk: string
  }
  answers: Answers
  free_text: string | null
  is_minor: boolean
  emergency_contact: string | null
  date_of_birth: string
  trend: Trend
}

export interface RegisterResult {
  confirm_email: boolean
  user: User | null
}

export interface RegisterPayload {
  full_name: string
  email: string
  password: string
  date_of_birth: string
  gender?: string
  occupation?: string
  language?: string
  phone: string
  emergency_contact: string
  guardian_name?: string
  guardian_email?: string
}

// --- chat ("Talk to IRIS") ---------------------------------------------------------------------------------------------------------------------
export interface ReplyItem {
  title: string
  how: string
}
/** Everything the person may see. The server never sends an urgency label, score or reason. */
export interface Helpline {
  name: string
  detail: string
  number: string
  tel: string
}
/** How to present a reply. Presentation only: never shown to the person as a word. */
export type Layout = 'tips' | 'celebrate' | 'support' | 'help_now'
export interface SupportReply {
  layout: Layout
  helplines: Helpline[]
  intro: string
  listening: string
  self_help: ReplyItem[]
  reach_out: string[]
  crisis_lead: string
  crisis_lines: string[]
  show_crisis_resources: boolean
  emergency_footer: string
  closing: string
  a_person_may_reach_out: boolean
  companion?: string | null
}
export type CareStatus = 'waiting' | 'being_read' | 'reviewed'
export interface ChatMessage {
  id: number
  conversation_id: string | null
  text: string
  created_at: string
  reply: SupportReply
  care_status: CareStatus
  status_text: string
  can_rate: boolean
  helpful: boolean | null
}

// --- doctor ---------------------------------------------------------------------------------------------------------------------------------
export interface DoctorMe {
  full_name: string
  specialty: string
  registration_number: string
  languages: string[]
  on_duty: boolean
  on_duty_changed_at: string | null
}

export interface DoctorOfferPrompt {
  id: number
  reason: 'urgent_message' | 'high_checkin' | 'reviewer' | 'self_help' | 'trend'
  title: string
  body: string
}
export interface Consult {
  id: number
  state: 'open' | 'accepted' | 'in_session' | 'closed' | 'cancelled'
  status_text: string
  created_at: string
  doctor_name: string | null
  doctor_specialty: string | null
  doctor_registration_number: string | null
  helplines: Helpline[]
  waiting_long: boolean
}
export interface DoctorOffer {
  case_id: number
  first_name: string
  age: number | null
  created_at: string
  source: string
  urgent: boolean
  reason: 'urgent_message' | 'high_checkin' | 'reviewer' | 'self_help' | 'trend' | null
  waiting_minutes: number
  overdue: boolean
  priority: 'low' | 'medium' | 'high' | null
  is_minor: boolean
  recent_messages: { text: string; created_at: string }[]
  checkin: { baseline_risk: string; safety_flag: boolean; phq9: number | null; gad7: number | null; created_at: string } | null
}
export interface ThreadMessage {
  id: number
  sender_role: 'user' | 'doctor'
  mine: boolean
  text: string
  created_at: string
  urgent: boolean
  flag?: 'worrying' | 'urgent' | null
}
export type YesNo = 'yes' | 'no' | 'not_assessed'
export interface SessionNoteInput {
  mode: 'chat' | 'video' | 'both'
  concerns: string
  observations?: string | null
  ideation: YesNo
  plan: YesNo
  intent: YesNo
  means_access: YesNo
  previous_attempt: YesNo
  protective_factors: string
  risk_level: 'low' | 'medium' | 'high'
  safety_plan: 'not_needed' | 'created' | 'updated' | 'reviewed'
  safety_plan_copy_given: boolean
  impression?: string | null
  actions_taken: string
  follow_up: string
  follow_up_date?: string | null
  referral?: string | null
  emergency_services_contacted: boolean
}
export interface CaseDetail {
  case_id: number
  state: string
  full_name: string
  age: number
  is_minor: boolean
  guardian_name: string | null
  guardian_consent_status: string | null
  phone: string | null
  emergency_contact: string | null
  video_used: boolean
  urgent: boolean
  reason: 'urgent_message' | 'high_checkin' | 'reviewer' | 'self_help' | 'trend' | null
  trend: Trend | null
}
export interface SessionNote extends SessionNoteInput {
  case_id: number
  doctor_name: string
  created_at: string
}
export interface CallSignal {
  id: number
  sender_role: 'user' | 'doctor'
  kind: 'request' | 'accept' | 'decline' | 'end' | 'offer' | 'answer' | 'ice'
  payload: Record<string, unknown> | null
}
export interface CaseSummary {
  profile: { first_name: string; age: number; gender: string | null; occupation: string | null; language: string; language_name?: string | null; is_minor: boolean }
  checkin: {
    created_at: string
    baseline_risk: string
    phq9: number | null
    phq9_band: string | null
    gad7: number | null
    gad7_band: string | null
    safety_flag: boolean
    urgency_floor: string | null
  } | null
  bullets: string[]
  narrative: string
  chat: { count: number; concerning: number; explicit: number; topics: string[]; latest: string | null }
  recent_messages: { text: string; created_at: string }[]
  ai_allowed: boolean
  ai_available: boolean
  ai_pending: boolean
  ai_summary: string | null
  ai_summary_at: string | null
  ai_disclosure: string
}
export interface DoctorCase {
  case_id: number
  first_name: string
  state: string
  urgent: boolean
  reason: 'urgent_message' | 'high_checkin' | 'reviewer' | 'self_help' | 'trend' | null
  accepted_at: string | null
}

// --- reviewer: the human review queue for messages ---------------------------------------------------------------------------------------------
export type Priority = 'low' | 'medium' | 'high'
export interface ReviewerMessageSummary {
  id: number
  user_name: string
  created_at: string
  priority: Priority
  status: string
  rule_flagged: boolean
  reviewer_raised: boolean
  baseline_floor: string
  opened: boolean
  urgent: boolean
}
export interface UrgentAlerts {
  urgent_waiting: number
  urgent_unopened: number
  oldest_unopened_seconds: number | null
  latest_urgent_id: number | null
  doctor_requests_waiting: number
  doctor_requests_overdue: number
}
export interface ReviewEvent {
  id: number
  kind: 'escalation' | 'judgement'
  from_urgency: string | null
  to_urgency: string
  notes: string
  reviewer_name: string
  created_at: string
}
export interface ReviewerMessage {
  id: number
  user_id: string
  user_name: string
  user_email: string
  text: string
  created_at: string
  priority: Priority
  initial_priority: string
  status: string
  rule_level: string
  rule_hits: string[]
  baseline_floor: string
  baseline_known: boolean
  baseline_risk: string | null
  checkin_id: number | null
  reasons: string[]
  reviewer_note: string
  model_version: string
  policy_version: string
  reply_shown: SupportReply
  history: ReviewEvent[]
  conversation: { id: number; text: string; created_at: string; priority: string; reply: string }[]
}

// --- behaviour over time (reviewers and doctors only) -------------------------------------------------------------------------------------------
export interface TrendCheckin {
  created_at: string
  phq9: number | null
  gad7: number | null
  risk: string
}
export interface Trend {
  status: 'worse' | 'steady' | 'better' | 'unknown'
  reasons: string[]
  checkins: TrendCheckin[]
  weekly: number[]
  message_worse: boolean
  summary: string
  weeks: { start: string; end: string; messages: { id: number; text: string; created_at: string; priority: string }[] }[]
}
export interface AiNote {
  available: boolean
  note: string | null
  disclosure: string
}
export interface AiNotes {
  available: boolean
  worries: { label: string; count: number }[]
  warning_signs: { label: string; count: number }[]
  disclosure: string
}

/** One row per student in the reviewer queue (no message text, answers or contact details). */
export interface ReviewerStudentRow {
  user_id: string
  full_name: string
  priority: 'low' | 'medium' | 'high' | 'unknown'
  worse: boolean
  waiting_messages: number
  oldest_waiting_at: string | null
  last_activity_at: string
  reviewed: boolean
  reviewed_at: string | null
  reviewed_by: string | null
}

export interface StudentRecord extends ReviewerStudentRow {
  email: string
  age: number
  is_minor: boolean
  occupation: string | null
  language: string
  phone: string | null
  emergency_contact: string | null
  checkin: ReviewerCheckin | null
  trend: Trend
  messages: { id: number; text: string; created_at: string; priority: string; status: string }[]
}
