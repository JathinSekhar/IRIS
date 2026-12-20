import { Sparkles, TrendingDown, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { ApiError } from '../lib/api'
import type { AiNotes, Trend } from '../lib/types'
import { Button, cx } from './ui'

const STATUS: Record<Trend['status'], { label: string; tone: string }> = {
  worse: { label: 'Getting worse', tone: 'bg-red-50 text-red-700 ring-red-200' },
  steady: { label: 'Steady', tone: 'bg-slate-100 text-slate-700 ring-slate-200' },
  better: { label: 'Getting better', tone: 'bg-emerald-50 text-emerald-700 ring-emerald-200' },
  unknown: { label: 'Not enough to tell', tone: 'bg-slate-100 text-slate-600 ring-slate-200' },
}

const fmtDay = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

function NoteList({ title, items }: { title: string; items: AiNotes['worries'] }) {
  return (
    <div>
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{title}</p>
      {items.length ? (
        <ul className="mt-1.5 flex flex-wrap gap-1.5">
          {items.map((n) => (
            <li key={n.label} className="rounded-full bg-white px-2.5 py-0.5 text-xs text-slate-700 ring-1 ring-slate-200">
              {n.label} <span className="text-slate-400">×{n.count}</span>
            </li>
          ))}
        </ul>
      ) : <p className="mt-1 text-sm text-slate-500">None found.</p>}
    </div>
  )
}

/** Behaviour over time, for reviewers and doctors. Rules set the status; the AI notes are an optional guess beside it. */
export function TrendPanel({ trend, loadNotes }: { trend: Trend; loadNotes: () => Promise<AiNotes> }) {
  const [notes, setNotes] = useState<AiNotes | null>(null)
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState('')
  const s = STATUS[trend.status]
  const peak = Math.max(1, ...trend.weekly)
  const [week, setWeek] = useState<number | null>(null)
  const weeks = trend.weeks ?? []
  const range = (w: Trend['weeks'][number]) => `${fmtDay(w.start)}–${fmtDay(w.end)}`

  async function getNotes() {
    setBusy(true)
    setFailed('')
    try {
      setNotes(await loadNotes())
    } catch (e) {
      setFailed(e instanceof ApiError ? e.message : 'AI notes aren\u2019t available right now.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="trend-title" className="mt-5 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="trend-title" className="text-sm font-medium text-slate-900">Behaviour over time</h3>
        <span className={cx('inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset', s.tone)}>
          {trend.status === 'worse' && <TrendingDown className="size-3.5" aria-hidden />}
          {trend.status === 'better' && <TrendingUp className="size-3.5" aria-hidden />}
          {s.label}
        </span>
      </div>

      {trend.summary && (
        <p className="mt-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800">
          <span className="font-medium">Now: </span>{trend.summary}
        </p>
      )}

      {trend.reasons.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-700">
          {trend.reasons.map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Check-ins</p>
          {trend.checkins.length ? (
            <table className="mt-1.5 w-full text-sm">
              <thead className="text-left text-xs text-slate-500">
                <tr><th className="font-normal">Date</th><th className="font-normal">PHQ-9</th><th className="font-normal">GAD-7</th><th className="font-normal">Risk</th></tr>
              </thead>
              <tbody className="text-slate-800">
                {trend.checkins.map((c) => (
                  <tr key={c.created_at}>
                    <td>{fmtDay(c.created_at)}</td><td>{c.phq9 ?? '–'}</td><td>{c.gad7 ?? '–'}</td><td className="capitalize">{c.risk}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className="mt-1 text-sm text-slate-500">No completed check-ins.</p>}
        </div>
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Worrying messages per week</p>
          <div className="mt-2 flex h-20 items-end gap-2">
            {trend.weekly.map((n, i) => (
              <button key={i} type="button" disabled={!n} onClick={() => setWeek(week === i ? null : i)} aria-pressed={week === i}
                aria-label={`${weeks[i] ? range(weeks[i]) : `Week ${i + 1}`}: ${n} worrying message${n === 1 ? '' : 's'}${n ? (n === 1 ? ', show it' : ', show them') : ''}`}
                className={cx('flex flex-1 flex-col items-center gap-1 rounded', n > 0 && 'cursor-pointer hover:opacity-80', week === i && 'ring-2 ring-slate-400 ring-offset-2')}>
                <span className="text-[11px] font-medium text-slate-600">{n}</span>
                <span className={cx('w-full rounded-t', n ? 'bg-red-400' : 'bg-slate-200')} style={{ height: `${Math.max(6, (n / peak) * 40)}px` }} />
                <span className="whitespace-nowrap text-[10px] text-slate-500">{weeks[i] ? range(weeks[i]) : ''}</span>
              </button>
            ))}
          </div>
          <p className="mt-1 text-[11px] text-slate-400">Click a bar to see its messages</p>
        </div>
      </div>

      {week !== null && weeks[week] && (
        <div className="mt-3 rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-xs font-medium text-slate-600">Worrying messages, {range(weeks[week])}</p>
          <ul className="mt-1.5 divide-y divide-slate-100 text-sm">
            {weeks[week].messages.map((m) => (
              <li key={m.id} className="flex gap-3 py-1.5">
                <span className="w-14 shrink-0 text-xs text-slate-500">{fmtDay(m.created_at)}</span>
                <span className="min-w-0 flex-1 text-slate-800">{m.text}</span>
                <span className="shrink-0 text-xs capitalize text-slate-600">{m.priority}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-4 border-t border-slate-200 pt-4">
        {notes ? (
          notes.available ? (
            <div className="space-y-3">
              <NoteList title="Worries mentioned" items={notes.worries} />
              <NoteList title="Warning signs" items={notes.warning_signs} />
              <p className="text-xs text-slate-500">{notes.disclosure}</p>
            </div>
          ) : <p className="text-sm text-slate-500">AI notes aren&rsquo;t available right now.</p>
        ) : (
          <Button variant="secondary" onClick={() => void getNotes()} loading={busy}>
            <Sparkles className="size-4" aria-hidden /> AI notes
          </Button>
        )}
        {failed && <p className="mt-2 text-sm text-red-700">{failed}</p>}
      </div>
    </section>
  )
}
