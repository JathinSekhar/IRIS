import { AlertTriangle, Check, ChevronRight, Phone, ShieldAlert, Stethoscope } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Card, Spinner, cx } from '../components/ui'
import ReviewerMessages from './ReviewerMessages'
import { TrendPanel } from '../components/TrendPanel'
import { api, ApiError } from '../lib/api'
import { BAND_LABEL } from '../lib/questionnaire'
import type { Answer, Question, Questionnaire, ReviewerStudentRow, StudentRecord, UrgentAlerts } from '../lib/types'

const BAND_STYLE: Record<string, string> = {
  minimal: 'text-emerald-700', mild: 'text-sky-700', moderate: 'text-amber-700',
  moderately_severe: 'text-orange-700', severe: 'text-red-700',
}

function answerText(q: Question, a: Answer | undefined): string {
  if (a === undefined) return 'Skipped'
  if (typeof a === 'string') return a
  if (Array.isArray(a)) return a.map((v) => q.options.find((o) => o.value === v)?.label ?? v).join(', ')
  return q.options.find((o) => o.value === a)?.label ?? String(a)
}

const DOT: Record<string, string> = { high: 'bg-red-600', medium: 'bg-amber-500', low: 'bg-emerald-600', unknown: 'bg-slate-400' }
const time = (iso: string) => {
  const d = new Date(iso)
  return d.toDateString() === new Date().toDateString()
    ? d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
    : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}
const ago = (iso: string) => {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  return m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`
}
/** "Sunita Sharma, +91 90000 10006" -> name and a number the phone can dial. */
function splitContact(v: string) {
  const i = v.search(/[+\d]/)
  const name = (i > 0 ? v.slice(0, i) : '').replace(/[,\s-]+$/, '')
  const number = i >= 0 ? v.slice(i).trim() : ''
  return { name, number, tel: number.replace(/[^\d+]/g, '') }
}

function Dot({ p }: { p: string }) {
  return <span className={cx('inline-block size-2 shrink-0 rounded-full', DOT[p] ?? DOT.unknown)} aria-hidden />
}

function Stat({ label, value, note, accent }: { label: string; value: number; note: string; accent?: boolean }) {
  return (
    <div className={cx('rounded-xl border bg-white px-4 py-3', accent && value > 0 ? 'border-red-200' : 'border-slate-200')}>
      <p className="text-xs text-slate-500">{label}</p>
      <p className={cx('mt-0.5 text-2xl font-semibold', accent && value > 0 ? 'text-red-700' : 'text-slate-900')}>{value}</p>
      <p className="text-[11px] text-slate-500">{note}</p>
    </div>
  )
}

const FILTERS = [['all', 'All'], ['high', 'High'], ['worse', 'Getting worse'], ['waiting', 'Messages waiting']] as const
type Filter = (typeof FILTERS)[number][0]

function StudentQueue({ refreshKey }: { refreshKey: number }) {
  const [rows, setRows] = useState<ReviewerStudentRow[] | null>(null)
  const [qn, setQn] = useState<Questionnaire | null>(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<StudentRecord | null>(null)
  const [detailError, setDetailError] = useState('')
  const [opening, setOpening] = useState(false)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const openSeq = useRef(0)

  // Loading the list is an audited action: once on mount, and again only when something new arrives or the reviewer acts.
  const load = () => api.reviewerStudents().then(setRows).catch((e) => setError(e instanceof ApiError ? e.message : 'Could not load students.'))
  const loaded = useRef(-1)
  useEffect(() => {
    if (loaded.current === refreshKey) return
    loaded.current = refreshKey
    void load()
    if (!qn) api.questionnaire().then(setQn).catch(() => undefined)
  }, [refreshKey]) // eslint-disable-line react-hooks/exhaustive-deps

  /** Opening a record is a deliberate click. The server writes an audit entry for each one. */
  async function open(id: string) {
    const seq = ++openSeq.current
    setSelected(id)
    setDetail(null)
    setDetailError('')
    setOpening(true)
    try {
      const d = await api.reviewerStudent(id)
      if (seq === openSeq.current) setDetail(d)
    } catch (e) {
      if (seq === openSeq.current) setDetailError(e instanceof ApiError ? e.message : 'Could not open this student.')
    } finally {
      if (seq === openSeq.current) setOpening(false)
    }
  }

  if (error) return <Alert>{error}</Alert>
  if (!rows || !qn) return <Spinner label="Loading students" />

  const open_ = rows.filter((r) => !r.reviewed)
  const waiting = rows.flatMap((r) => (r.oldest_waiting_at ? [r.oldest_waiting_at] : [])).sort()
  const doneToday = rows.filter((r) => r.reviewed && r.reviewed_at && new Date(r.reviewed_at).toDateString() === new Date().toDateString()).length
  const shown = rows.filter((r) =>
    r.full_name.toLowerCase().includes(query.trim().toLowerCase()) &&
    (filter === 'all' || (filter === 'high' && r.priority === 'high') || (filter === 'worse' && r.worse) || (filter === 'waiting' && r.waiting_messages > 0)))

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl font-medium text-slate-900">Review queue</h1>
          <p className="mt-1 text-sm text-slate-600">
            {new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })} · every record you open is logged
          </p>
        </div>
        <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search students" aria-label="Search students"
          className="h-9 w-56 rounded-lg border border-slate-300 bg-white px-3 text-sm outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100" />
      </div>

      <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="High risk" value={open_.filter((r) => r.priority === 'high').length} note="needs follow-up" accent />
        <Stat label="Getting worse" value={rows.filter((r) => r.worse).length} note="over the last 2 weeks" />
        <Stat label="Messages waiting" value={rows.reduce((n, r) => n + r.waiting_messages, 0)} note={waiting.length ? `oldest ${ago(waiting[0])}` : 'none waiting'} />
        <Stat label="Done today" value={doneToday} note={`of ${rows.length} student${rows.length === 1 ? '' : 's'}`} />
      </div>

      {rows.length === 0 ? (
        <Card className="mt-6 p-10 text-center text-slate-600">No students have checked in or written yet.</Card>
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,5fr)]">
          <Card className="self-start overflow-hidden">
            <div className="flex flex-wrap gap-1.5 border-b border-slate-100 px-3 py-2.5" role="group" aria-label="Filter students">
              {FILTERS.map(([id, label]) => (
                <button key={id} onClick={() => setFilter(id)} aria-pressed={filter === id}
                  className={cx('rounded-md px-2 py-0.5 text-xs ring-1 ring-inset', filter === id ? 'bg-slate-900 text-white ring-slate-900' : 'text-slate-600 ring-slate-200 hover:bg-slate-50')}>
                  {label}
                </button>
              ))}
            </div>
            <ul className="divide-y divide-slate-100" aria-label="Students">
              {shown.length === 0 && <li className="px-4 py-6 text-center text-sm text-slate-500">No students match.</li>}
              {shown.map((r) => (
                <li key={r.user_id}>
                  <button onClick={() => void open(r.user_id)} aria-current={r.user_id === selected}
                    className={cx('w-full px-4 py-3 text-left hover:bg-slate-50', r.user_id === selected && 'bg-slate-50 shadow-[inset_3px_0_0_theme(colors.slate.900)]')}>
                    <span className="flex items-center gap-2">
                      <Dot p={r.reviewed ? 'unknown' : r.priority} />
                      <span className={cx('min-w-0 flex-1 truncate text-sm', r.reviewed ? 'text-slate-500' : 'font-medium text-slate-900')}>{r.full_name}</span>
                      <span className="shrink-0 text-xs text-slate-500">{time(r.last_activity_at)}</span>
                    </span>
                    <span className="mt-1 flex items-center gap-2 pl-4 text-xs text-slate-500">
                      {r.reviewed ? (
                        <span className="flex items-center gap-1 whitespace-nowrap"><Check className="size-3" aria-hidden />Done for now{r.reviewed_at && ` · ${time(r.reviewed_at)}`}</span>
                      ) : (
                        <span className="capitalize">{r.priority === 'unknown' ? 'No check-in' : r.priority}</span>
                      )}
                      {r.worse && <span className="whitespace-nowrap rounded px-1.5 py-px text-[11px] text-red-700 ring-1 ring-inset ring-red-200">Getting worse</span>}
                      {r.waiting_messages > 0 && <span className="ml-auto whitespace-nowrap">{r.waiting_messages} new</span>}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>

          {detail ? (
            <StudentDetail s={detail} qn={qn} onChanged={async () => { await load(); await open(detail.user_id) }} />
          ) : detailError ? (
            <Alert>{detailError}</Alert>
          ) : opening ? (
            <Spinner label="Opening student" />
          ) : (
            <Card className="grid min-h-48 place-items-center p-10 text-center text-sm text-slate-500">Select a student to see everything about them.</Card>
          )}
        </div>
      )}
    </div>
  )
}

function ContactCard({ label, name, number, tel, urgent }: { label: string; name: string; number: string; tel: string; urgent?: boolean }) {
  return (
    <div className={cx('rounded-lg border p-3', urgent ? 'border-red-200' : 'border-slate-200')}>
      <p className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-sm text-slate-900">{name || 'Not given'}</p>
      <p className="text-xs text-slate-500">{number || 'No number'}</p>
      {tel && (
        <a href={`tel:${tel}`} className="mt-2 inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50">
          <Phone className="size-3.5" aria-hidden /> Call
        </a>
      )}
    </div>
  )
}

function Section({ title, right, children }: { title: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="border-t border-slate-100 px-6 py-4">
      <div className="mb-2 flex items-center justify-between gap-3">
        <h3 className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{title}</h3>
        {right}
      </div>
      {children}
    </section>
  )
}

function StudentDetail({ s, qn, onChanged }: { s: StudentRecord; qn: Questionnaire; onChanged: () => Promise<void> }) {
  const [busy, setBusy] = useState<'' | 'done' | 'offer'>('')
  const [note, setNote] = useState('')
  const c = s.checkin
  const ec = splitContact(s.emergency_contact ?? '')
  const high = s.priority === 'high' && !s.reviewed
  const waiting = s.messages.filter((m) => m.status === 'pending_human_review').length

  async function act(kind: 'done' | 'offer') {
    setBusy(kind)
    setNote('')
    try {
      if (kind === 'offer') {
        const r = await api.reviewerStudentOfferDoctor(s.user_id)
        setNote(r.offered ? 'A doctor has been offered. The student decides.' : 'An offer or a doctor request is already open for this student.')
      } else {
        await api.reviewerStudentDone(s.user_id)
        await onChanged()
      }
    } catch (e) {
      setNote(e instanceof ApiError ? e.message : 'That did not work. Try again.')
    } finally {
      setBusy('')
    }
  }

  return (
    <Card className="self-start overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 px-6 py-4">
        <div className="flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-full bg-slate-100 text-sm font-medium text-slate-700" aria-hidden>
            {s.full_name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase()}
          </span>
          <div>
            <h2 className="text-lg font-medium text-slate-900">{s.full_name}</h2>
            <p className="text-xs text-slate-500">
              {s.age}{s.is_minor && ' (minor)'} · {s.occupation ?? 'Occupation not given'} · {s.email}
              {c && ` · last check-in ${time(c.created_at)}`}
            </p>
          </div>
        </div>
        <div className="text-right">
          <p className={cx('flex items-center justify-end gap-1.5 text-sm font-medium', high ? 'text-red-700' : 'text-slate-700')}>
            <Dot p={s.priority} />{s.priority === 'unknown' ? 'No check-in yet' : `${s.priority[0].toUpperCase()}${s.priority.slice(1)} priority`}
          </p>
          <p className="text-xs text-slate-500">{s.reviewed ? `Done for now${s.reviewed_by ? ` by ${s.reviewed_by}` : ''}` : 'Not yet reviewed'}</p>
        </div>
      </div>

      <div className="grid gap-3 border-t border-slate-100 px-6 py-4 sm:grid-cols-2">
        <ContactCard label="Emergency contact" name={ec.name} number={ec.number} tel={ec.tel} urgent={high} />
        <ContactCard label="Student" name={s.full_name} number={s.phone ?? ''} tel={(s.phone ?? '').replace(/[^\d+]/g, '')} />
      </div>

      <div className="border-t border-slate-100 px-6 pb-4">
        <TrendPanel trend={s.trend} loadNotes={() => api.reviewerStudentAiNotes(s.user_id)} />
      </div>

      {c && (c.scores.safety.flag || c.free_text) && (
        <Section title="Safety">
          {c.scores.safety.flag && (
            <p className={cx('flex gap-2 text-sm', c.scores.safety.escalate ? 'text-red-700' : 'text-amber-800')}>
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
              <span>
                Suicide risk screen (C-SSRS): <span className="font-medium capitalize">{c.scores.safety.tier_label}</span>.{' '}
                {c.scores.safety.escalate ? 'Needs prompt human follow-up.' : 'Self-harm thoughts endorsed. Crisis resources were shown to the student.'}
              </span>
            </p>
          )}
          {c.free_text && (
            <blockquote className="mt-3 border-l-2 border-slate-300 bg-slate-50 py-2 pl-3 pr-3 font-display text-[15px] leading-relaxed text-slate-800">
              {c.free_text}
            </blockquote>
          )}
        </Section>
      )}

      {c && (
        <Section title="Latest check-in scores" right={<span className="text-xs text-slate-500">{time(c.created_at)}</span>}>
          <dl className="grid gap-3 sm:grid-cols-2">
            {([['Depression (PHQ-9)', c.scores.phq9], ['Anxiety (GAD-7)', c.scores.gad7]] as const).map(([label, sc]) => (
              <div key={label} className="rounded-lg border border-slate-200 px-3 py-2">
                <dt className="text-xs text-slate-500">{label}</dt>
                <dd className="flex items-baseline gap-2">
                  <span className="text-xl font-semibold text-slate-900">{sc.score}</span>
                  <span className="text-xs text-slate-500">/ {sc.max}</span>
                  <span className={cx('ml-auto text-xs font-medium', BAND_STYLE[sc.band])}>{BAND_LABEL[sc.band]}</span>
                </dd>
              </div>
            ))}
          </dl>
        </Section>
      )}

      <Section title="Recent messages" right={<span className="text-xs text-slate-500">{waiting} waiting</span>}>
        {s.messages.length === 0 ? <p className="text-sm text-slate-500">No messages yet.</p> : (
          <ul className="divide-y divide-slate-100 text-sm">
            {s.messages.map((m) => (
              <li key={m.id} className="flex items-start gap-3 py-1.5">
                <span className="w-14 shrink-0 text-xs text-slate-500">{time(m.created_at)}</span>
                <span className="min-w-0 flex-1 text-slate-800">{m.text}</span>
                <span className="flex shrink-0 items-center gap-1.5 text-xs capitalize text-slate-600"><Dot p={m.priority} />{m.priority}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-xs text-slate-500">To raise or record a judgement on a single message, use the Messages tab.</p>
      </Section>

      {c && (
        <details className="group border-t border-slate-100 px-6 py-3">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900">
            <ChevronRight className="size-4 transition group-open:rotate-90" aria-hidden /> All check-in answers
          </summary>
          <div className="mt-2 divide-y divide-slate-100 text-sm">
            {qn.sections.map((sec) => {
              const qs = qn.questions.filter((q) => q.section === sec.id && q.id in c.answers && q.type !== 'text')
              if (!qs.length) return null
              return (
                <div key={sec.id} className="py-3">
                  <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{sec.title}</p>
                  <ul className="mt-2 space-y-1.5">
                    {qs.map((q) => (
                      <li key={q.id} className="flex justify-between gap-4">
                        <span className="text-slate-600">{q.prompt}</span>
                        <span className="shrink-0 text-right font-medium text-slate-900">{answerText(q, c.answers[q.id])}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )
            })}
          </div>
        </details>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50 px-6 py-3">
        <span className="text-xs text-slate-500" role="status">{note || 'Actions are recorded in the audit log'}</span>
        <div className="flex gap-2">
          <Button variant="secondary" loading={busy === 'offer'} onClick={() => void act('offer')}>
            <Stethoscope className="size-4" aria-hidden /> Offer a doctor
          </Button>
          <Button loading={busy === 'done'} onClick={() => void act('done')}>
            <Check className="size-4" aria-hidden /> Done for now
          </Button>
        </div>
      </div>
    </Card>
  )
}

const age = (sec: number) => (sec < 60 ? `${sec}s` : `${Math.round(sec / 60)} min`)

/** Counts-only polling (no names, no text, not audited), so an urgent message shows up here within seconds of being sent. */
function useUrgentAlerts() {
  const [alerts, setAlerts] = useState<UrgentAlerts | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const last = useRef('')
  useEffect(() => {
    let stop = false
    const tick = () => {
      if (document.hidden) return
      api.reviewerAlerts()
        .then((a) => {
          if (stop) return
          setAlerts(a)
          const sig = `${a.urgent_waiting}:${a.latest_urgent_id}`
          if (last.current && sig !== last.current) setRefreshKey((k) => k + 1)
          last.current = sig
        })
        .catch(() => undefined)
    }
    tick()
    const id = window.setInterval(tick, 4000)
    return () => {
      stop = true
      window.clearInterval(id)
    }
  }, [])
  useEffect(() => {
    const n = alerts?.urgent_unopened ?? 0
    document.title = n > 0 ? `(${n}) Urgent waiting · IRIS` : 'IRIS'
    return () => {
      document.title = 'IRIS'
    }
  }, [alerts?.urgent_unopened])
  return { alerts, refreshKey }
}

/** The reviewer's home: two queues, both audited. Students first (one row each, everything on one page); messages (the chat) in the second tab. An urgent message raises a banner at once. */
export default function Reviewer() {
  const [tab, setTab] = useState<'checkins' | 'messages'>('checkins')
  const { alerts, refreshKey } = useUrgentAlerts()
  const tabs = [['checkins', 'Students'], ['messages', 'Messages']] as const
  const unopened = alerts?.urgent_unopened ?? 0
  const doctorWaiting = alerts?.doctor_requests_waiting ?? 0
  const doctorOverdue = alerts?.doctor_requests_overdue ?? 0
  return (
    <div>
      {doctorWaiting > 0 && (
        <div role="status" className="mb-3 flex items-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm font-medium text-amber-900">
          <ShieldAlert className="size-5 shrink-0" aria-hidden />
          {doctorWaiting} urgent doctor request{doctorWaiting > 1 ? 's' : ''} waiting for a doctor to accept
        </div>
      )}
      {doctorOverdue > 0 && (
        <div role="alert" className="mb-3 flex items-center gap-2 rounded-xl border-2 border-red-300 bg-red-50 px-4 py-2.5 text-sm font-medium text-red-900">
          <ShieldAlert className="size-5 shrink-0" aria-hidden />
          {doctorOverdue} doctor request{doctorOverdue > 1 ? 's have' : ' has'} waited longer than the goal with nobody accepting. Consider contacting
          the person or finding a doctor.
        </div>
      )}
      {unopened > 0 && (
        <div role="alert" className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900">
          <span className="flex items-center gap-2 font-medium">
            <ShieldAlert className="size-5 shrink-0 animate-pulse" aria-hidden />
            {unopened} urgent message{unopened > 1 ? 's' : ''} waiting, not opened yet
            {alerts?.oldest_unopened_seconds != null && <span className="font-normal"> · oldest {age(alerts.oldest_unopened_seconds)}</span>}
          </span>
          {tab !== 'messages' && (
            <button onClick={() => setTab('messages')} className="rounded-lg bg-red-700 px-3.5 py-1.5 font-medium text-white hover:bg-red-800">
              Open messages
            </button>
          )}
        </div>
      )}
      <div role="tablist" aria-label="Review queues" className="mb-6 inline-flex rounded-lg bg-slate-100 p-1">
        {tabs.map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={cx('rounded-md px-4 py-1.5 text-sm font-medium', tab === id ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-600 hover:text-slate-900')}>
            {label}
            {id === 'messages' && (alerts?.urgent_waiting ?? 0) > 0 && (
              <span className="ml-1.5 rounded-full bg-red-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">{alerts?.urgent_waiting}</span>
            )}
          </button>
        ))}
      </div>
      {tab === 'checkins' ? <StudentQueue refreshKey={refreshKey} /> : <div><h1 className="font-display text-3xl font-medium text-slate-900">Message queue</h1><ReviewerMessages refreshKey={refreshKey} /></div>}
    </div>
  )
}
