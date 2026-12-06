'use client'

import { useMemo, useState } from 'react'
import {
  Building2,
  CalendarDays,
  CheckCircle2,
  GraduationCap,
  MailCheck,
  Plus,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  XCircle,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import type { ScheduleEvent } from '@/lib/moki-data'
import { useMoki } from '../moki-store'
import { Card, CardTitle, EmptyState, PageHeader } from '../shared'
import { ScheduleTimeline } from '../schedule-timeline'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

const PERSONAL_DOMAINS = new Set([
  'gmail.com',
  'googlemail.com',
  'yahoo.com',
  'yahoo.co.in',
  'yahoo.co.uk',
  'outlook.com',
  'hotmail.com',
  'live.com',
  'msn.com',
  'icloud.com',
  'me.com',
  'proton.me',
  'protonmail.com',
  'aol.com',
  'zoho.com',
])

type ScheduleFilter = 'all' | 'tasks' | 'routines' | 'proposed'

function getCurrentWeekDays(anchor: Date) {
  const dayOfWeek = anchor.getDay()
  const diffToMonday = dayOfWeek === 0 ? -6 : 1 - dayOfWeek
  const monday = new Date(anchor)
  monday.setHours(0, 0, 0, 0)
  monday.setDate(anchor.getDate() + diffToMonday)

  return Array.from({ length: 7 }, (_, idx) => {
    const d = new Date(monday)
    d.setDate(monday.getDate() + idx)
    const yyyy = d.getFullYear()
    const mm = String(d.getMonth() + 1).padStart(2, '0')
    const dd = String(d.getDate()).padStart(2, '0')
    return {
      isoDate: `${yyyy}-${mm}-${dd}`,
      shortDay: d.toLocaleDateString('en-US', { weekday: 'short' }),
      fullDay: d.toLocaleDateString('en-US', { weekday: 'long' }),
      monthDay: d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
      dateNum: String(d.getDate()),
    }
  })
}

function formatClock(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

export function ScheduleView() {
  const {
    profile,
    tasks,
    routines,
    weeklyPlan,
    weeklyPlanLoading,
    generateWeeklyPlan,
    resolveWeeklyPlan,
    connectOrgMail,
    disconnectOrgMail,
    proposeFromOrgEmail,
    addRoutine,
    removeRoutine,
    workspaceError,
  } = useMoki()

  const [today] = useState(() => new Date())
  const weekDays = useMemo(() => getCurrentWeekDays(today), [today])
  const todayIdx = Math.max(
    0,
    weekDays.findIndex((d) => {
      const yyyy = today.getFullYear()
      const mm = String(today.getMonth() + 1).padStart(2, '0')
      const dd = String(today.getDate()).padStart(2, '0')
      return d.isoDate === `${yyyy}-${mm}-${dd}`
    }),
  )
  const [selected, setSelected] = useState(todayIdx)
  const [filter, setFilter] = useState<ScheduleFilter>('all')

  const [addingRoutine, setAddingRoutine] = useState(false)
  const [routineTitle, setRoutineTitle] = useState('')
  const [routineDay, setRoutineDay] = useState(WEEKDAYS[todayIdx] ?? 'Monday')
  const [routineStart, setRoutineStart] = useState('09:00')
  const [routineEnd, setRoutineEnd] = useState('11:00')
  const [routineSaving, setRoutineSaving] = useState(false)

  const [orgEmailInput, setOrgEmailInput] = useState('')
  const [orgConnecting, setOrgConnecting] = useState(false)
  const [orgError, setOrgError] = useState<string | null>(null)
  const [scanOpen, setScanOpen] = useState(false)
  const [noticeText, setNoticeText] = useState('')
  const [senderInput, setSenderInput] = useState('')
  const [scanBanner, setScanBanner] = useState<string | null>(null)

  const connectedOrgEmail = profile?.integration_permissions?.work_email ?? null
  const connectedOrgKind = profile?.integration_permissions?.work_email_kind ?? null

  const typedDomain = orgEmailInput.includes('@')
    ? orgEmailInput.split('@')[1]?.trim().toLowerCase() ?? ''
    : ''
  const looksPersonalDomain = Boolean(typedDomain && PERSONAL_DOMAINS.has(typedDomain))

  const eventsByDay = useMemo(() => {
    const map = new Map<string, Array<ScheduleEvent & { kind: ScheduleFilter }>>()
    for (const day of weekDays) {
      const dayEvents: Array<ScheduleEvent & { kind: ScheduleFilter }> = []
      const dayLower = day.fullDay.toLowerCase()

      for (const r of routines) {
        if (r.days.some((d) => d.toLowerCase() === dayLower)) {
          dayEvents.push({
            id: `routine-${r.id}-${day.isoDate}`,
            time: r.start_time,
            end: r.end_time,
            title: r.title,
            place: 'Protected routine',
            tone: 'butter',
            kind: 'routines',
          })
        }
      }

      for (const t of tasks) {
        if (!t.done && t.start && t.end && t.start.slice(0, 10) === day.isoDate) {
          dayEvents.push({
            id: `task-${t.id}`,
            time: formatClock(t.start),
            end: formatClock(t.end),
            title: t.title,
            place: t.note || (t.priority === 'high' ? 'High priority task' : 'Scheduled task'),
            tone: 'mint',
            kind: 'tasks',
          })
        }
      }

      if (weeklyPlan && !weeklyPlan.applied) {
        for (const p of weeklyPlan.plan.scheduled_tasks ?? []) {
          const pDate = p.date ?? p.start.slice(0, 10)
          if (pDate === day.isoDate) {
            dayEvents.push({
              id: `proposed-${p.id ?? p.title}-${p.start}`,
              time: formatClock(p.start),
              end: formatClock(p.end),
              title: `${p.title} (Proposed)`,
              place: weeklyPlan.source_email
                ? `Sunny proposal from ${weeklyPlan.source_email} · awaiting approval`
                : 'Sunny weekly proposal · awaiting approval',
              tone: 'lavender',
              kind: 'proposed',
            })
          }
        }
      }

      dayEvents.sort((a, b) => a.time.localeCompare(b.time))
      map.set(day.isoDate, dayEvents)
    }
    return map
  }, [routines, tasks, weekDays, weeklyPlan])

  const selectedDay = weekDays[selected] ?? weekDays[0]
  const rawDayEvents = eventsByDay.get(selectedDay.isoDate) ?? []
  const selectedEvents =
    filter === 'all' ? rawDayEvents : rawDayEvents.filter((ev) => ev.kind === filter)

  const scheduledHours = useMemo(() => {
    let totalMinutes = 0
    for (const t of tasks) {
      if (!t.done && t.start && t.end) {
        const ms = new Date(t.end).getTime() - new Date(t.start).getTime()
        if (!Number.isNaN(ms) && ms > 0) totalMinutes += ms / 60000
      }
    }
    return (totalMinutes / 60).toFixed(1)
  }, [tasks])

  const flexibleCount = tasks.filter((t) => !t.done && (!t.start || !t.end)).length

  async function submitRoutine(e: React.FormEvent) {
    e.preventDefault()
    if (!routineTitle.trim() || routineSaving) return
    setRoutineSaving(true)
    try {
      await addRoutine({
        title: routineTitle.trim(),
        days: [routineDay],
        start_time: routineStart,
        end_time: routineEnd,
      })
      setRoutineTitle('')
      setAddingRoutine(false)
    } finally {
      setRoutineSaving(false)
    }
  }

  async function handleConnectOrgEmail(e: React.FormEvent) {
    e.preventDefault()
    setOrgError(null)
    if (looksPersonalDomain) {
      setOrgError(
        `Personal domain @${typedDomain} is blocked by policy. Connect your student (.edu/.ac) or organizational email instead.`,
      )
      return
    }
    setOrgConnecting(true)
    const ok = await connectOrgMail(orgEmailInput.trim())
    setOrgConnecting(false)
    if (ok) {
      setOrgEmailInput('')
      setScanOpen(true)
    }
  }

  async function handleProposeFromOrgSources(e: React.FormEvent) {
    e.preventDefault()
    setScanBanner(null)
    const trimmed = noticeText.trim()
    if (!trimmed) return

    const res = await proposeFromOrgEmail({
      messages: senderInput.trim()
        ? [{ sender: senderInput.trim(), subject: 'Institutional Schedule Notice', body: trimmed }]
        : [],
      ics_or_notice_text: senderInput.trim() ? '' : trimmed,
      start_date: weekDays[0].isoDate,
    })

    if (res) {
      const blocked = res.filtered_personal_count ?? 0
      const proposed = res.plan.scheduled_tasks.length
      setScanBanner(
        `Sunny analyzed your ${res.work_email_kind ?? 'organizational'} feed (${res.source_email}), blocked ${blocked} personal item(s), and proposed ${proposed} schedule block(s) for review.`,
      )
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="My Schedule"
        title="A week with room to breathe."
        description="Sunny plans around your protected routines and verified student or organizational emails—never personal mail."
        action={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setAddingRoutine((v) => !v)}
              className="inline-flex items-center gap-2 rounded-full border border-border bg-white px-4 py-2.5 text-sm font-medium text-plum hover:bg-muted"
            >
              <Plus className="size-4" aria-hidden="true" /> Add routine
            </button>
            <button
              type="button"
              onClick={() => setScanOpen((v) => !v)}
              className="inline-flex items-center gap-2 rounded-full border border-lavender bg-lavender/40 px-4 py-2.5 text-sm font-medium text-plum hover:bg-lavender/65"
            >
              <MailCheck className="size-4" aria-hidden="true" /> Org / Student Mail
            </button>
            <button
              type="button"
              disabled={weeklyPlanLoading}
              onClick={() => void generateWeeklyPlan(weekDays[0].isoDate)}
              className="inline-flex items-center gap-2 rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory shadow-soft transition-all hover:-translate-y-0.5 disabled:opacity-50"
            >
              <Sparkles className="size-4" aria-hidden="true" />
              {weeklyPlanLoading ? 'Planning…' : 'Generate week plan'}
            </button>
          </div>
        }
      />

      {workspaceError && (
        <div role="alert" className="mb-4 rounded-2xl border border-destructive/30 bg-peach/40 px-4 py-3 text-sm text-plum">
          {workspaceError}
        </div>
      )}

      {/* Organizational / Student Email Card (Personal Emails Blocked) */}
      <Card className="mb-6 border-lavender bg-white">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <span className="flex size-11 shrink-0 items-center justify-center rounded-2xl bg-lavender text-plum">
              {connectedOrgKind === 'student' ? (
                <GraduationCap className="size-5" aria-hidden="true" />
              ) : (
                <Building2 className="size-5" aria-hidden="true" />
              )}
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-serif text-xl text-plum">
                  Sunny Institutional Email &amp; Calendar Feed
                </h2>
                <span className="inline-flex items-center gap-1 rounded-full bg-mint/70 px-2.5 py-0.5 font-rounded text-[11px] font-semibold text-plum">
                  <ShieldCheck className="size-3.5 text-[#2f7d57]" aria-hidden="true" />
                  Personal emails strictly blocked
                </span>
              </div>
              <p className="mt-1 text-xs text-plum-soft">
                {connectedOrgEmail
                  ? `Connected ${connectedOrgKind === 'student' ? 'student' : 'organizational'} email: ${connectedOrgEmail}. Consumer personal addresses (@gmail.com, @yahoo.com, @outlook.com) cannot be used here.`
                  : 'Connect your university (.edu / .ac) or company email so Sunny can prepare schedule proposals from institutional notices without reading personal mail.'}
              </p>
            </div>
          </div>

          {connectedOrgEmail && (
            <button
              type="button"
              onClick={() => void disconnectOrgMail()}
              className="rounded-full border border-border bg-ivory px-3.5 py-1.5 text-xs font-medium text-plum-soft hover:text-plum"
            >
              Disconnect
            </button>
          )}
        </div>

        {!connectedOrgEmail ? (
          <form onSubmit={handleConnectOrgEmail} className="mt-4 flex flex-col gap-2.5 sm:flex-row sm:items-center">
            <input
              type="email"
              value={orgEmailInput}
              onChange={(e) => {
                setOrgEmailInput(e.target.value)
                setOrgError(null)
              }}
              placeholder="you@university.edu or you@company.com"
              required
              className="flex-1 rounded-full border border-input bg-ivory px-4 py-2 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
            />
            <button
              type="submit"
              disabled={!orgEmailInput.trim() || orgConnecting || looksPersonalDomain}
              className="rounded-full bg-plum px-5 py-2 text-sm font-semibold text-ivory disabled:opacity-45"
            >
              {orgConnecting ? 'Verifying…' : 'Connect Org / Student Email'}
            </button>
          </form>
        ) : (
          scanOpen && (
            <form onSubmit={handleProposeFromOrgSources} className="mt-4 space-y-3 rounded-3xl border border-border bg-ivory p-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="org-sender" className="mb-1 block text-xs font-semibold text-plum">
                    Sender email (optional — personal senders auto-filtered)
                  </label>
                  <input
                    id="org-sender"
                    type="text"
                    value={senderInput}
                    onChange={(e) => setSenderInput(e.target.value)}
                    placeholder="e.g. registrar@university.edu or team@company.com"
                    className="w-full rounded-2xl border border-input bg-white px-3.5 py-2 text-xs text-plum"
                  />
                </div>
                <div className="flex items-end text-[11px] text-plum-soft">
                  Tip: Paste a department/course notice OR an institutional `.ics` schedule snippet (`BEGIN:VEVENT ...`) below.
                </div>
              </div>
              <textarea
                rows={4}
                value={noticeText}
                onChange={(e) => setNoticeText(e.target.value)}
                placeholder="Paste institutional email notice (e.g. 'CS-301 Midsem Review shifted to Dec 9, 10:00-11:30 AM') or .ics calendar text..."
                className="w-full rounded-2xl border border-input bg-white p-3 text-xs text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="submit"
                  disabled={!noticeText.trim() || weeklyPlanLoading}
                  className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-2 text-xs font-semibold text-ivory disabled:opacity-45"
                >
                  <Sparkles className="size-3.5" aria-hidden="true" />
                  {weeklyPlanLoading ? 'Analyzing…' : 'Generate Sunny Proposal'}
                </button>
                <button
                  type="button"
                  onClick={() => setScanOpen(false)}
                  className="rounded-full border border-border bg-white px-3.5 py-1.5 text-xs text-plum-soft"
                >
                  Close
                </button>
              </div>
            </form>
          )
        )}

        {(looksPersonalDomain || orgError) && (
          <p className="mt-2.5 flex items-center gap-1.5 rounded-2xl border border-destructive/30 bg-peach/45 px-3 py-2 text-xs text-plum">
            <ShieldAlert className="size-4 shrink-0 text-[#c2410c]" aria-hidden="true" />
            <span>
              {orgError ||
                `Personal email domain (@${typedDomain}) cannot be used by Sunny. Use your institutional or student email.`}
            </span>
          </p>
        )}

        {scanBanner && (
          <p className="mt-3 rounded-2xl border border-mint bg-mint/45 px-3.5 py-2 text-xs font-medium text-plum">
            {scanBanner}
          </p>
        )}
      </Card>

      {addingRoutine && (
        <form onSubmit={submitRoutine} className="mb-6 animate-pop-in rounded-[1.75rem] border border-border bg-white p-5 shadow-soft">
          <h2 className="font-serif text-xl text-plum">Add protected routine</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-4">
            <input
              value={routineTitle}
              onChange={(e) => setRoutineTitle(e.target.value)}
              placeholder="e.g. Deep work block"
              className="rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50 sm:col-span-2"
            />
            <select
              value={routineDay}
              onChange={(e) => setRoutineDay(e.target.value)}
              className="rounded-full border border-input bg-ivory px-3 py-2 text-sm text-plum"
            >
              {WEEKDAYS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <div className="flex items-center gap-2">
              <input
                type="time"
                value={routineStart}
                onChange={(e) => setRoutineStart(e.target.value)}
                aria-label="Start time"
                className="w-full rounded-full border border-input bg-ivory px-3 py-2 text-sm text-plum"
              />
              <span className="text-plum-soft">–</span>
              <input
                type="time"
                value={routineEnd}
                onChange={(e) => setRoutineEnd(e.target.value)}
                aria-label="End time"
                className="w-full rounded-full border border-input bg-ivory px-3 py-2 text-sm text-plum"
              />
            </div>
          </div>
          <div className="mt-4 flex gap-2">
            <button
              type="submit"
              disabled={!routineTitle.trim() || routineSaving}
              className="rounded-full bg-plum px-4 py-2 text-sm font-semibold text-ivory disabled:opacity-40"
            >
              {routineSaving ? 'Saving…' : 'Save routine'}
            </button>
            <button
              type="button"
              onClick={() => setAddingRoutine(false)}
              className="rounded-full border border-border px-4 py-2 text-sm font-medium text-plum"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      <div role="tablist" aria-label="Choose a day" className="mb-6 grid grid-cols-7 gap-1.5 sm:gap-3">
        {weekDays.map((d, i) => {
          const dayItems = eventsByDay.get(d.isoDate) ?? []
          const hasProposed = dayItems.some((ev) => ev.kind === 'proposed')
          return (
            <button
              key={d.isoDate}
              type="button"
              role="tab"
              aria-selected={selected === i}
              onClick={() => setSelected(i)}
              className={cn(
                'flex flex-col items-center rounded-3xl border px-2 py-3 transition-all hover:-translate-y-0.5 sm:py-4',
                selected === i ? 'border-plum bg-plum text-ivory shadow-lift' : 'border-border bg-white text-plum',
              )}
            >
              <span className="font-rounded text-xs opacity-75 sm:text-sm">{d.shortDay}</span>
              <span className="font-serif text-2xl sm:text-3xl">{d.dateNum}</span>
              <span className="mt-1 flex h-2 gap-1" aria-label={`${dayItems.length} events`}>
                {Array.from({ length: Math.min(dayItems.length, 4) }).map((_, dotIdx) => (
                  <span
                    key={dotIdx}
                    className={cn(
                      'size-1.5 rounded-full',
                      hasProposed && dotIdx === 0
                        ? 'bg-[#e0704f]'
                        : selected === i
                          ? 'bg-butter'
                          : 'bg-plum/30',
                    )}
                  />
                ))}
              </span>
            </button>
          )
        })}
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
            <CardTitle>
              {selectedDay.fullDay}, {selectedDay.monthDay}
            </CardTitle>
            <div className="flex flex-wrap gap-1">
              {(
                [
                  { id: 'all', label: 'All' },
                  { id: 'tasks', label: 'Tasks' },
                  { id: 'routines', label: 'Routines' },
                  { id: 'proposed', label: 'Proposed' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilter(tab.id)}
                  className={cn(
                    'rounded-full px-3 py-1 font-rounded text-xs font-medium transition-colors',
                    filter === tab.id ? 'bg-plum text-ivory' : 'bg-ivory text-plum-soft hover:text-plum',
                  )}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          {selectedEvents.length === 0 ? (
            <EmptyState
              icon={CalendarDays}
              tone="bg-butter"
              title="Nothing scheduled for this view"
              body="Add flexible tasks in My Tasks, import an institutional notice, or click Generate week plan to let Sunny find open slots."
            />
          ) : (
            <ScheduleTimeline events={selectedEvents} />
          )}
        </Card>

        <div className="flex flex-col gap-4">
          <Card className="bg-butter">
            <span className="flex size-12 items-center justify-center rounded-2xl bg-white/80">
              <ShieldCheck className="size-6 text-plum" aria-hidden="true" />
            </span>
            <h2 className="mt-4 font-serif text-2xl text-plum">
              {weeklyPlan ? 'Weekly plan proposal ready' : 'Sunny weekly planner'}
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-plum/80">
              {weeklyPlan
                ? `Proposed ${weeklyPlan.plan.scheduled_tasks.length} scheduled task(s) across ${weeklyPlan.plan.week_start} to ${weeklyPlan.plan.week_end}.${
                    weeklyPlan.filtered_personal_count
                      ? ` Blocked ${weeklyPlan.filtered_personal_count} personal email(s).`
                      : ''
                  } Review and approve to save.`
                : routines.length > 0
                  ? `${routines.length} protected routine(s) configured. Sunny keeps those blocks untouched.`
                  : 'Add protected routines, flexible tasks, or connect your student/work email to generate proposals.'}
            </p>

            {weeklyPlan && (
              <div className="mt-4 flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={weeklyPlanLoading}
                  onClick={() => void resolveWeeklyPlan(weeklyPlan.proposal_id, 'approve')}
                  className="inline-flex items-center gap-1.5 rounded-full bg-mint px-4 py-2 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5 disabled:opacity-50"
                >
                  <CheckCircle2 className="size-3.5 text-[#2f7d57]" aria-hidden="true" />
                  Approve &amp; apply
                </button>
                <button
                  type="button"
                  disabled={weeklyPlanLoading}
                  onClick={() => void resolveWeeklyPlan(weeklyPlan.proposal_id, 'reject')}
                  className="inline-flex items-center gap-1.5 rounded-full bg-white/80 px-4 py-2 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5 disabled:opacity-50"
                >
                  <XCircle className="size-3.5 text-[#c2410c]" aria-hidden="true" />
                  Reject
                </button>
              </div>
            )}

            <dl className="mt-6 grid grid-cols-3 gap-2">
              <div className="rounded-2xl bg-white/70 p-3">
                <dt className="font-rounded text-xs text-plum-soft">Scheduled</dt>
                <dd className="font-serif text-xl text-plum">{scheduledHours}h</dd>
              </div>
              <div className="rounded-2xl bg-white/70 p-3">
                <dt className="font-rounded text-xs text-plum-soft">Routines</dt>
                <dd className="font-serif text-xl text-plum">{routines.length}</dd>
              </div>
              <div className="rounded-2xl bg-white/70 p-3">
                <dt className="font-rounded text-xs text-plum-soft">Flexible</dt>
                <dd className="font-serif text-xl text-plum">{flexibleCount}</dd>
              </div>
            </dl>
          </Card>

          {routines.length > 0 && (
            <Card>
              <CardTitle>Protected routines</CardTitle>
              <ul className="flex flex-col gap-2">
                {routines.map((r) => (
                  <li key={r.id} className="flex items-center justify-between gap-2 rounded-2xl bg-ivory px-3.5 py-2.5 text-sm text-plum">
                    <div>
                      <p className="font-medium">{r.title}</p>
                      <p className="font-rounded text-xs text-plum-soft">
                        {r.days.join(', ')} · {r.start_time}–{r.end_time}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => removeRoutine(r.id)}
                      className="rounded-full p-1.5 text-plum-soft hover:bg-peach/50 hover:text-plum"
                      aria-label={`Delete routine ${r.title}`}
                    >
                      <Trash2 className="size-4" />
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
