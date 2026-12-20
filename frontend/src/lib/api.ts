import type {
  Answers,
  ChatMessage,
  CheckinResult,
  Questionnaire,
  RegisterPayload,
  RegisterResult,
  ReviewerStudentRow,
  StudentRecord,
  ReviewerMessage,
  ReviewerMessageSummary,
  UrgentAlerts,
  User,
  DoctorMe,
  Consult,
  DoctorOffer,
  DoctorCase,
  ThreadMessage,
  SessionNote,
  SessionNoteInput,
  CaseDetail,
  CallSignal,
  CaseSummary,
  DoctorOfferPrompt,
  Profile,
  ProfileInput,
  ConsultHistory,
  Conversation, AiNote, AiNotes } from './types'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

const FIELD_LABELS: Record<string, string> = {
  email: 'Email',
  password: 'Password',
  full_name: 'Name',
  date_of_birth: 'Date of birth',
  guardian_email: "Guardian's email",
  guardian_name: "Guardian's name",
}

/** FastAPI returns `detail` as a string, or as a list of validation errors. */
function messageFrom(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { loc?: (string | number)[]; msg?: string; type?: string }
    const field = first.loc?.[first.loc.length - 1]
    const label = typeof field === 'string' ? FIELD_LABELS[field] : undefined
    if (first.type === 'string_too_short' && field === 'password') return 'Your password needs at least 8 characters.'
    if (first.type?.startsWith('value_error') && field === 'email') return 'Enter a valid email address.'
    return label ? `${label}: ${first.msg ?? 'is invalid'}` : (first.msg ?? 'Something in the form is invalid.')
  }
  if (status >= 500) return 'Something went wrong on our side. Please try again.'
  return 'Something went wrong. Please try again.'
}

/** Endpoints where a 401 means "wrong credentials / bad link", not "your session expired". */
const NO_REFRESH = [
  '/api/auth/login',
  '/api/auth/register',
  '/api/auth/refresh',
  '/api/auth/logout',
  '/api/auth/forgot-password',
  '/api/auth/reset-password',
]

const ACCESS_REQUIRED = 'Access password required.'          // devtools/demo_server.py, online mode
const PUBLIC_PATHS = ['/', '/emergency']

let refreshing: Promise<boolean> | null = null

/** Ask the server to swap the refresh cookie for a new session. Concurrent callers share one request. */
function refreshSession(): Promise<boolean> {
  refreshing ??= fetch('/api/auth/refresh', { method: 'POST', credentials: 'same-origin' })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

async function request<T>(path: string, init: RequestInit = {}, retried = false): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, {
      credentials: 'same-origin',
      ...init,
      headers: { ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
    })
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.")
  }
  // Online demo only: the site's access password is missing (the server answers every API call this way until it is entered).
  // Reloading lets the server show its password page and come back here. The public pages just carry on as "not signed in".
  if (res.status === 401 && (await res.clone().json().catch(() => null))?.detail === ACCESS_REQUIRED) {
    if (!PUBLIC_PATHS.includes(window.location.pathname)) window.location.reload()
    throw new ApiError(401, 'Not signed in')
  }
  // The short-lived access token expired: renew it once, silently, and repeat the request.
  if (res.status === 401 && !retried && !NO_REFRESH.includes(path) && (await refreshSession())) {
    return request<T>(path, init, true)
  }
  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, messageFrom(body, res.status))
  return body as T
}

const post = <T>(path: string, data?: unknown) =>
  request<T>(path, { method: 'POST', body: data === undefined ? undefined : JSON.stringify(data) })

export const api = {
  me: () => request<User>('/api/auth/me'),
  login: (email: string, password: string) => post<User>('/api/auth/login', { email, password }),
  register: (data: RegisterPayload) => post<RegisterResult>('/api/auth/register', data),
  logout: () => post<void>('/api/auth/logout'),
  forgotPassword: (email: string) => post<void>('/api/auth/forgot-password', { email }),
  resetPassword: (access_token: string, password: string) =>
    post<void>('/api/auth/reset-password', { access_token, password }),
  profile: () => request<Profile>('/api/profile'),
  consultHistory: () => request<ConsultHistory[]>('/api/consults/history'),
  updateProfile: (data: ProfileInput) => post<Profile>('/api/profile', data),
  acceptConsent: (version: string) => post<User>('/api/consent', { version }),
  questionnaire: () => request<Questionnaire>('/api/checkin/questionnaire'),
  submitCheckin: (answers: Answers) => post<CheckinResult>('/api/checkin', { answers }),
  skipCheckin: () => post<CheckinResult>('/api/checkin', { skipped: true }),
  reviewerStudents: () => request<ReviewerStudentRow[]>('/api/reviewer/students'),
  reviewerStudent: (id: string) => request<StudentRecord>(`/api/reviewer/students/${id}`),
  reviewerStudentDone: (id: string) => post<{ reviewed: boolean }>(`/api/reviewer/students/${id}/reviewed`),
  reviewerStudentOfferDoctor: (id: string) => post<{ offered: boolean; reason: string | null }>(`/api/reviewer/students/${id}/offer-doctor`),
  reviewerStudentAiNotes: (id: string) => post<AiNotes>(`/api/reviewer/students/${id}/ai-notes`),
  doctorAiNotes: (caseId: number) => post<AiNotes>(`/api/doctor/cases/${caseId}/ai-notes`),
  sendMessage: (text: string, conversation_id?: string) =>
    post<ChatMessage>('/api/messages', conversation_id && conversation_id !== 'earlier' ? { text, conversation_id } : { text }),
  rateMessage: (id: number, helpful: boolean) => post<ChatMessage>(`/api/messages/${id}/feedback`, { helpful }),
  messages: (conversation?: string) =>
    request<ChatMessage[]>(conversation ? `/api/messages?conversation=${encodeURIComponent(conversation)}` : '/api/messages'),
  conversations: () => request<Conversation[]>('/api/messages/conversations'),
  doctorMe: () => request<DoctorMe>('/api/doctor/me'),
  doctorAvailability: (on_duty: boolean) => post<DoctorMe>('/api/doctor/availability', { on_duty }),
  currentConsult: () => request<Consult | null>('/api/consults/current'),
  consultNotice: () => request<{ share_notice: string }>('/api/consults/notice'),
  requestDoctor: (share: boolean, share_ai = false, offer_id: number | null = null) =>
    post<Consult>('/api/consults', { share, share_ai, offer_id }),
  doctorOffer: () => request<DoctorOfferPrompt | null>('/api/consults/offer'),
  dismissOffer: (id: number) => post<void>(`/api/consults/offer/${id}/dismiss`),
  reviewerMessageAiNote: (messageId: number) => post<AiNote>(`/api/reviewer/messages/${messageId}/ai-note`),
  reviewerOfferDoctor: (messageId: number) => post<{ offered: boolean; reason: string | null }>(`/api/reviewer/messages/${messageId}/offer-doctor`),
  cancelConsult: (id: number) => post<Consult>(`/api/consults/${id}/cancel`),
  doctorOffers: () => request<DoctorOffer[]>('/api/doctor/offers'),
  doctorCases: () => request<DoctorCase[]>('/api/doctor/cases'),
  acceptOffer: (id: number) => post<DoctorCase>(`/api/doctor/offers/${id}/accept`),
  declineOffer: (id: number) => post<void>(`/api/doctor/offers/${id}/decline`),
  consultMessages: (id: number) => request<ThreadMessage[]>(`/api/consults/${id}/messages`),
  sendConsultMessage: (id: number, text: string) => post<ThreadMessage>(`/api/consults/${id}/messages`, { text }),
  doctorCaseMessages: (id: number) => request<ThreadMessage[]>(`/api/doctor/cases/${id}/messages`),
  sendDoctorCaseMessage: (id: number, text: string) => post<ThreadMessage>(`/api/doctor/cases/${id}/messages`, { text }),
  closeCase: (id: number, note: SessionNoteInput) => post<SessionNote>(`/api/doctor/cases/${id}/close`, note),
  iceServers: () => request<{ ice_servers: unknown[] }>('/api/consults/ice'),
  consultCallPost: (id: number, kind: CallSignal['kind'], payload?: Record<string, unknown> | null) =>
    post<CallSignal>(`/api/consults/${id}/call`, { kind, payload: payload ?? null }),
  consultCallPoll: (id: number, after: number) => request<CallSignal[]>(`/api/consults/${id}/call?after=${after}`),
  doctorCallPost: (id: number, kind: CallSignal['kind'], payload?: Record<string, unknown> | null) =>
    post<CallSignal>(`/api/doctor/cases/${id}/call`, { kind, payload: payload ?? null }),
  doctorCallPoll: (id: number, after: number) => request<CallSignal[]>(`/api/doctor/cases/${id}/call?after=${after}`),
  startCase: (id: number) => post<DoctorCase>(`/api/doctor/cases/${id}/start`),
  caseSummary: (id: number) => request<CaseSummary>(`/api/doctor/cases/${id}/summary`),
  doctorCaseDetail: (id: number) => request<CaseDetail>(`/api/doctor/cases/${id}`),
  doctorCaseNote: (id: number) => request<SessionNote>(`/api/doctor/cases/${id}/note`),
  reviewerAlerts: () => request<UrgentAlerts>('/api/reviewer/alerts'),
  reviewerMessages: () => request<ReviewerMessageSummary[]>('/api/reviewer/messages'),
  reviewerMessage: (id: number) => request<ReviewerMessage>(`/api/reviewer/messages/${id}`),
  escalateMessage: (id: number, to: 'medium' | 'high', reason: string) =>
    post<ReviewerMessage>(`/api/reviewer/messages/${id}/escalate`, { to, reason }),
  reviewMessage: (id: number, urgency: 'low' | 'medium' | 'high', notes: string) =>
    post<ReviewerMessage>(`/api/reviewer/messages/${id}/review`, { urgency, notes }),
}
