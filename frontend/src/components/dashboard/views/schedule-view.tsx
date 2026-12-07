'use client'

import { useEffect, useMemo, useState } from 'react'
import {
  Building2,
  CalendarDays,
  CalendarRange,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  GraduationCap,
  MailCheck,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  XCircle,
} from 'lucide-react'
import type { Priority, ScheduleEvent } from '@/lib/moki-data'
import { isLocalDevAuthEnabled } from '@/lib/auth'
import { cn } from '@/lib/utils'
import {
  fetchGmailOAuthStatus,
  startGmailOAuthFlow,
  type GmailOAuthStatusResponse,
} from '@/workflow/client'
import { useMoki } from '../moki-store'
import { Card, CardTitle, EmptyState, PageHeader } from '../shared'
import { ScheduleTimeline } from '../schedule-timeline'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const WEEKDAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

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

type CalendarMode = 'week' | 'month'
type ScheduleFilter = 'all' | 'tasks' | 'routines' | 'proposed'

function toIsoDate(d: Date): string {
  const yyyy = d.getFullYear()
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${yyyy}-${mm}-${dd}`
}

function addDays(d: Date, delta: number): Date {
  const next = new Date(d)
  next.setDate(next.getDate() + delta)
  return next
}

function formatClock(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

function getRollingDays(anchor: Date, count = 7) {
  return Array.from({ length: count }, (_, idx) => {
    const d = addDays(anchor, idx)
    return {
      date: d,
      isoDate: toIsoDate(d),
      shortDay: d.toLocaleDateString('en-US', { weekday: 'short' }),
      fullDay: d.toLocaleDateString('en-US', { weekday: 'long' }),
      monthDay: d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
      dateNum: String(d.getDate()),
    }
  })
}

function getMonthGrid(anchor: Date) {
  const year = anchor.getFullYear()
  const month = anchor.getMonth()
  const firstOfMonth = new Date(year, month, 1)
  const monIndex = (firstOfMonth.getDay() + 6) % 7 // Mon=0..Sun=6
  const gridStart = addDays(firstOfMonth, -monIndex)

  return Array.from({ length: 42 }, (_, idx) => {
    const d = addDays(gridStart, idx)
    return {
      date: d,
      isoDate: toIsoDate(d),
      inCurrentMonth: d.getMonth() === month,
      dateNum: String(d.getDate()),
    }
  })
}

export function ScheduleView() {
  const {
    authUser,
    authLoading,
    profile,
    tasks,
    routines,
    weeklyPlan,
    weeklyPlanLoading,
    generateWeeklyPlan,
    clearWeeklyPlan,
    resolveWeeklyPlan,
    connectOrgMail,
    disconnectOrgMail,
    proposeFromOrgEmail,
    syncGmailSchedule,
    addTask,
    addRoutine,
    removeRoutine,
    workspaceError,
  } = useMoki()

  const [today] = useState(() => {
    const d = new Date()
    d.setHours(0, 0, 0, 0)
    return d
  })
  const todayIso = toIsoDate(today)

  const [calendarMode, setCalendarMode] = useState<CalendarMode>('week')
  const [viewAnchor, setViewAnchor] = useState<Date>(today)
  const [selectedIso, setSelectedIso] = useState<string>(todayIso)
  const [horizonDays, setHorizonDays] = useState<7 | 14>(7)
  const [filter, setFilter] = useState<ScheduleFilter>('all')

  // Quick "+ Plan Event / Task" drawer for ANY selected date
  const [addingPlan, setAddingPlan] = useState(false)
  const [planKind, setPlanKind] = useState<'fixed' | 'flexible'>('fixed')
  const [planTitle, setPlanTitle] = useState('')
  const [planDate, setPlanDate] = useState(todayIso)
  const [planStart, setPlanStart] = useState('10:00')
  const [planEnd, setPlanEnd] = useState('11:00')
  const [planDuration, setPlanDuration] = useState(60)
  const [planPriority, setPlanPriority] = useState<Priority>('medium')
  const [planSaving, setPlanSaving] = useState(false)

  // Protected routine drawer
  const [addingRoutine, setAddingRoutine] = useState(false)
  const [routineTitle, setRoutineTitle] = useState('')
  const [routineDay, setRoutineDay] = useState(
    today.toLocaleDateString('en-US', { weekday: 'long' }),
  )
  const [routineStart, setRoutineStart] = useState('09:00')
  const [routineEnd, setRoutineEnd] = useState('11:00')
  const [routineSaving, setRoutineSaving] = useState(false)

  // Institutional email scanner
  const [orgEmailInput, setOrgEmailInput] = useState('')
  const [orgConnecting, setOrgConnecting] = useState(false)
  const [orgError, setOrgError] = useState<string | null>(null)
  const [scanOpen, setScanOpen] = useState(false)
  const [noticeText, setNoticeText] = useState('')
  const [senderInput, setSenderInput] = useState('')
  const [scanBanner, setScanBanner] = useState<string | null>(null)
  const [gmailStatus, setGmailStatus] = useState<GmailOAuthStatusResponse | null>(null)
  const [gmailBusy, setGmailBusy] = useState(false)

  const connectedOrgEmail = profile?.integration_permissions?.work_email ?? null
  const connectedOrgKind = profile?.integration_permissions?.work_email_kind ?? null

  useEffect(() => {
    let active = true
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search)
      const gmailState = params.get('gmail')
      const gmailErr = params.get('gmail_error')
      if (gmailState === 'connected') {
        setScanBanner('Gmail read-only OAuth connected! Click "Sync Gmail" to check institutional notices.')
      } else if (gmailErr) {
        setOrgError(gmailErr)
      }
      if (gmailState || gmailErr) {
        params.delete('gmail')
        params.delete('gmail_error')
        const qs = params.toString()
        window.history.replaceState({}, '', `${window.location.pathname}${qs ? `?${qs}` : ''}`)
      }
    }
    if (authLoading || (!authUser && !isLocalDevAuthEnabled())) {
      return () => {
        active = false
      }
    }
    void fetchGmailOAuthStatus()
      .then((res) => {
        if (active) setGmailStatus(res)
      })
      .catch(() => {
        // Non-blocking status check
      })
    return () => {
      active = false
    }
  }, [authLoading, authUser, connectedOrgEmail])

  const typedDomain = orgEmailInput.includes('@')
    ? orgEmailInput.split('@')[1]?.trim().toLowerCase() ?? ''
    : ''
  const looksPersonalDomain = Boolean(typedDomain && PERSONAL_DOMAINS.has(typedDomain))

  const weekDays = useMemo(() => getRollingDays(viewAnchor, 7), [viewAnchor])
  const monthCells = useMemo(() => getMonthGrid(viewAnchor), [viewAnchor])
  const visibleIsoList = useMemo(
    () => (calendarMode === 'week' ? weekDays.map((d) => d.isoDate) : monthCells.map((c) => c.isoDate)),
    [calendarMode, weekDays, monthCells],
  )

  const hasActiveProposal = Boolean(
    weeklyPlan &&
      !weeklyPlan.applied &&
      !weeklyPlan.nothing_to_schedule &&
      weeklyPlan.requires_approval &&
      weeklyPlan.proposal_id &&
      (weeklyPlan.plan.scheduled_tasks?.length ?? 0) > 0,
  )

  const eventsByDay = useMemo(() => {
    const map = new Map<string, Array<ScheduleEvent & { kind: ScheduleFilter }>>()
    const uniqueIsos = new Set([...visibleIsoList, selectedIso])

    for (const iso of uniqueIsos) {
      const parsed = new Date(`${iso}T00:00:00`)
      const dayLower = parsed.toLocaleDateString('en-US', { weekday: 'long' }).toLowerCase()
      const dayEvents: Array<ScheduleEvent & { kind: ScheduleFilter }> = []

      for (const r of routines) {
        if (r.days.some((d) => d.toLowerCase() === dayLower)) {
          dayEvents.push({
            id: `routine-${r.id}-${iso}`,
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
        if (!t.done && t.start && t.end && t.start.slice(0, 10) === iso) {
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

      if (hasActiveProposal && weeklyPlan) {
        for (const p of weeklyPlan.plan.scheduled_tasks ?? []) {
          const pDate = p.date ?? p.start.slice(0, 10)
          if (pDate === iso) {
            dayEvents.push({
              id: `proposed-${p.id ?? p.title}-${p.start}`,
              time: formatClock(p.start),
              end: formatClock(p.end),
              title: `${p.title} (Proposed)`,
              place: weeklyPlan.source_email
                ? `Sunny proposal from ${weeklyPlan.source_email} · awaiting approval`
                : 'Sunny proposal · awaiting approval',
              tone: 'lavender',
              kind: 'proposed',
            })
          }
        }
      }

      dayEvents.sort((a, b) => a.time.localeCompare(b.time))
      map.set(iso, dayEvents)
    }
    return map
  }, [visibleIsoList, selectedIso, routines, tasks, hasActiveProposal, weeklyPlan])

  const selectedDateObj = useMemo(() => new Date(`${selectedIso}T00:00:00`), [selectedIso])
  const selectedDayTitle = selectedDateObj.toLocaleDateString('en-US', {
    weekday: 'long',
    month: 'short',
    day: 'numeric',
  })
  const rawDayEvents = eventsByDay.get(selectedIso) ?? []
  const selectedEvents =
    filter === 'all' ? rawDayEvents : rawDayEvents.filter((ev) => ev.kind === filter)

  const headerPeriodLabel =
    calendarMode === 'week'
      ? `${weekDays[0].monthDay} – ${weekDays[6].monthDay}, ${weekDays[6].date.getFullYear()}`
      : viewAnchor.toLocaleDateString('en-US', { month: 'long', year: 'numeric' })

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

  function shiftCalendar(direction: -1 | 1) {
    if (calendarMode === 'week') {
      const next = addDays(viewAnchor, direction * 7)
      setViewAnchor(next)
      setSelectedIso(toIsoDate(next))
    } else {
      const next = new Date(viewAnchor.getFullYear(), viewAnchor.getMonth() + direction, 1)
      setViewAnchor(next)
      setSelectedIso(toIsoDate(next))
    }
  }

  function jumpToToday() {
    setViewAnchor(today)
    setSelectedIso(todayIso)
    setPlanDate(todayIso)
  }

  async function submitPlannedItem(e: React.FormEvent) {
    e.preventDefault()
    if (!planTitle.trim() || planSaving) return
    setPlanSaving(true)
    try {
      const targetIso = planDate || selectedIso
      if (planKind === 'fixed') {
        const startIso = new Date(`${targetIso}T${planStart}:00`).toISOString()
        const endIso = new Date(`${targetIso}T${planEnd}:00`).toISOString()
        await addTask({
          title: planTitle.trim(),
          priority: planPriority,
          due: targetIso,
          agent: 'planner',
          start: startIso,
          end: endIso,
        })
      } else {
        const deadlineIso = new Date(`${targetIso}T23:59:00`).toISOString()
        await addTask({
          title: planTitle.trim(),
          priority: planPriority,
          due: targetIso,
          agent: 'planner',
          durationMinutes: planDuration,
          deadline: deadlineIso,
        })
      }
      setSelectedIso(targetIso)
      setPlanTitle('')
      setAddingPlan(false)
    } finally {
      setPlanSaving(false)
    }
  }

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
      start_date: selectedIso,
    })

    if (res) {
      if (res.nothing_to_schedule || !res.requires_approval) {
        setScanBanner(
          res.polite_message ||
            'No actionable deadlines or time slots needed scheduling from that notice.',
        )
      } else {
        const blocked = res.filtered_personal_count ?? 0
        setScanBanner(
          `Sunny analyzed your ${res.work_email_kind ?? 'organizational'} feed (${res.source_email}), blocked ${blocked} personal item(s), and proposed ${res.plan.scheduled_tasks.length} block(s).`,
        )
      }
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="My Schedule"
        title="Plan any week or month."
        description="Navigate across weeks or months, add fixed or flexible events on any day, and let Sunny scan your upcoming deadlines, notifications, and student/work notices."
        action={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                setPlanDate(selectedIso)
                setAddingPlan((v) => !v)
                setAddingRoutine(false)
              }}
              className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-2.5 text-sm font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5"
            >
              <Plus className="size-4" aria-hidden="true" /> Plan event / task
            </button>
            <button
              type="button"
              onClick={() => {
                setAddingRoutine((v) => !v)
                setAddingPlan(false)
              }}
              className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-4 py-2.5 text-sm font-medium text-plum hover:bg-muted"
            >
              <Plus className="size-4" aria-hidden="true" /> Routine
            </button>
            <button
              type="button"
              onClick={() => setScanOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-full border border-lavender bg-lavender/40 px-4 py-2.5 text-sm font-medium text-plum hover:bg-lavender/65"
            >
              <MailCheck className="size-4" aria-hidden="true" /> Student / Org Mail
            </button>
          </div>
        }
      />

      {workspaceError && (
        <div role="alert" className="mb-4 rounded-2xl border border-destructive/30 bg-peach/40 px-4 py-3 text-sm text-plum">
          {workspaceError}
        </div>
      )}

      {/* Compact Institutional Email Policy & Connection Strip */}
      <Card className="mb-5 border-lavender bg-white p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-2xl bg-lavender text-plum">
              {connectedOrgKind === 'student' ? (
                <GraduationCap className="size-5" aria-hidden="true" />
              ) : (
                <Building2 className="size-5" aria-hidden="true" />
              )}
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-serif text-base font-medium text-plum">
                  {connectedOrgEmail ? connectedOrgEmail : 'Connect Student / Organizational Mail'}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-mint/70 px-2.5 py-0.5 font-rounded text-[11px] font-semibold text-plum">
                  <ShieldCheck className="size-3 text-[#2f7d57]" aria-hidden="true" />
                  Personal emails blocked
                </span>
              </div>
              <p className="mt-0.5 text-xs text-plum-soft">
                {connectedOrgEmail
                  ? `Verified ${connectedOrgKind === 'student' ? 'student' : 'organizational'} account. Personal mail (@gmail.com, @yahoo.com, @outlook.com) is excluded from all Sunny proposals.`
                  : 'Link your .edu / .ac / company address so Sunny only uses institutional schedules and notices.'}
              </p>
            </div>
          </div>

          {connectedOrgEmail && (
            <div className="flex flex-wrap items-center gap-2">
              {gmailStatus?.gmail_oauth_connected ? (
                <button
                  type="button"
                  disabled={gmailBusy}
                  onClick={async () => {
                    setGmailBusy(true)
                    setOrgError(null)
                    try {
                      const res = await syncGmailSchedule()
                      if (res) {
                        const scheduledCount = res.proposal?.plan?.scheduled_tasks?.length ?? 0
                        const flaggedCount = res.proposal?.plan?.flagged_tasks?.length ?? 0
                        if (res.fetched_notices_count === 0) {
                          setScanBanner('Checked Gmail: no new institutional notices matched in this sync.')
                        } else if (scheduledCount > 0 || flaggedCount > 0) {
                          setScanBanner(
                            `Synced ${res.fetched_notices_count} notice(s) via Gmail (${res.sync_mode}) and prepared ${scheduledCount} schedule block(s)${flaggedCount > 0 ? ` and ${flaggedCount} review flag(s)` : ''} below.`,
                          )
                        } else {
                          setScanBanner(
                            `Synced ${res.fetched_notices_count} notice(s) via Gmail (${res.sync_mode}) — ${res.proposal?.polite_message || 'no concrete future deadlines or time slots found.'}`,
                          )
                        }
                      }
                    } catch (err) {
                      setOrgError(err instanceof Error ? err.message : 'Gmail notice sync failed.')
                    } finally {
                      setGmailBusy(false)
                    }
                  }}
                  className="inline-flex items-center gap-1 rounded-full bg-mint px-3.5 py-1.5 text-xs font-semibold text-plum"
                >
                  <RefreshCw className="size-3" aria-hidden="true" />
                  {gmailBusy ? 'Syncing…' : 'Sync Gmail'}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={gmailBusy}
                  onClick={async () => {
                    setGmailBusy(true)
                    setOrgError(null)
                    try {
                      const res = await startGmailOAuthFlow()
                      window.location.assign(res.authorization_url)
                    } catch (err) {
                      setOrgError(
                        err instanceof Error
                          ? err.message
                          : 'Gmail read-only OAuth requires backend Google OAuth credentials.',
                      )
                    } finally {
                      setGmailBusy(false)
                    }
                  }}
                  className="rounded-full border border-border bg-white px-3.5 py-1.5 text-xs font-semibold text-plum hover:bg-lavender/35"
                >
                  {gmailBusy ? 'Checking…' : 'Connect Gmail Read-Only'}
                </button>
              )}
              <button
                type="button"
                onClick={() => setScanOpen((v) => !v)}
                className="rounded-full border border-border bg-ivory px-3.5 py-1.5 text-xs font-semibold text-plum hover:bg-lavender/35"
              >
                {scanOpen ? 'Hide scanner' : 'Scan notice / .ics'}
              </button>
              <button
                type="button"
                onClick={() => void disconnectOrgMail()}
                className="rounded-full border border-border bg-white px-3 py-1.5 text-xs text-plum-soft hover:text-plum"
              >
                Disconnect
              </button>
            </div>
          )}
        </div>

        {!connectedOrgEmail ? (
          <form onSubmit={handleConnectOrgEmail} className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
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
              {orgConnecting ? 'Verifying…' : 'Verify & Connect'}
            </button>
          </form>
        ) : (
          scanOpen && (
            <form onSubmit={handleProposeFromOrgSources} className="mt-3 space-y-2.5 rounded-3xl border border-border bg-ivory p-4">
              <div className="grid gap-2.5 sm:grid-cols-2">
                <input
                  type="text"
                  value={senderInput}
                  onChange={(e) => setSenderInput(e.target.value)}
                  placeholder="Optional sender (e.g. registrar@study.iitm.ac.in)"
                  className="rounded-2xl border border-input bg-white px-3.5 py-2 text-xs text-plum"
                />
                <p className="flex items-center text-[11px] text-plum-soft">
                  Informational notices without actionable deadlines won&apos;t clutter your calendar.
                </p>
              </div>
              <textarea
                rows={3}
                value={noticeText}
                onChange={(e) => setNoticeText(e.target.value)}
                placeholder="Paste institutional notice or .ics VEVENT feed..."
                className="w-full rounded-2xl border border-input bg-white p-3 text-xs text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="submit"
                  disabled={!noticeText.trim() || weeklyPlanLoading}
                  className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-2 text-xs font-semibold text-ivory disabled:opacity-45"
                >
                  <Sparkles className="size-3.5" aria-hidden="true" />
                  {weeklyPlanLoading ? 'Analyzing…' : 'Analyze with Sunny'}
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
                `Personal domain (@${typedDomain}) is blocked by policy. Connect a student (.edu/.ac) or organizational email instead.`}
            </span>
          </p>
        )}

        {scanBanner && (
          <p className="mt-2.5 rounded-2xl border border-mint bg-mint/45 px-3.5 py-2 text-xs font-medium text-plum">
            {scanBanner}
          </p>
        )}
      </Card>

      {/* Inline "+ Plan Event / Task" Form on ANY Date */}
      {addingPlan && (
        <form onSubmit={submitPlannedItem} className="mb-6 animate-pop-in rounded-[1.75rem] border border-lavender bg-white p-5 shadow-soft">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-serif text-xl text-plum">Plan on any date</h2>
            <div className="inline-flex gap-1 rounded-full bg-ivory p-1">
              <button
                type="button"
                onClick={() => setPlanKind('fixed')}
                className={cn(
                  'rounded-full px-3 py-1 font-rounded text-xs font-semibold',
                  planKind === 'fixed' ? 'bg-plum text-ivory' : 'text-plum-soft',
                )}
              >
                Fixed Time Slot
              </button>
              <button
                type="button"
                onClick={() => setPlanKind('flexible')}
                className={cn(
                  'rounded-full px-3 py-1 font-rounded text-xs font-semibold',
                  planKind === 'flexible' ? 'bg-plum text-ivory' : 'text-plum-soft',
                )}
              >
                Flexible Deadline
              </button>
            </div>
          </div>

          <div className="mt-3 grid gap-3 sm:grid-cols-4">
            <input
              value={planTitle}
              onChange={(e) => setPlanTitle(e.target.value)}
              placeholder="e.g. ML Lab Review or Gym session"
              required
              className="rounded-2xl border border-input bg-ivory px-4 py-2 text-sm text-plum sm:col-span-2"
            />
            <input
              type="date"
              value={planDate}
              onChange={(e) => setPlanDate(e.target.value)}
              aria-label="Target date"
              className="rounded-full border border-input bg-ivory px-3.5 py-2 text-sm text-plum"
            />
            <select
              value={planPriority}
              onChange={(e) => setPlanPriority(e.target.value as Priority)}
              aria-label="Priority"
              className="rounded-full border border-input bg-ivory px-3.5 py-2 text-sm text-plum"
            >
              <option value="high">High priority</option>
              <option value="medium">Medium priority</option>
              <option value="low">Low priority</option>
            </select>
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            {planKind === 'fixed' ? (
              <div className="flex items-center gap-2">
                <input
                  type="time"
                  value={planStart}
                  onChange={(e) => setPlanStart(e.target.value)}
                  aria-label="Start time"
                  className="rounded-full border border-input bg-ivory px-3 py-1.5 text-sm text-plum"
                />
                <span className="text-plum-soft">–</span>
                <input
                  type="time"
                  value={planEnd}
                  onChange={(e) => setPlanEnd(e.target.value)}
                  aria-label="End time"
                  className="rounded-full border border-input bg-ivory px-3 py-1.5 text-sm text-plum"
                />
              </div>
            ) : (
              <div className="flex items-center gap-2 text-xs text-plum">
                <span>Duration:</span>
                <select
                  value={planDuration}
                  onChange={(e) => setPlanDuration(Number(e.target.value))}
                  className="rounded-full border border-input bg-ivory px-3 py-1.5 text-xs text-plum"
                >
                  <option value={30}>30 min</option>
                  <option value={60}>60 min</option>
                  <option value={90}>90 min</option>
                  <option value={120}>120 min</option>
                </select>
                <span className="text-plum-soft">Sunny can auto-fit this before {planDate}.</span>
              </div>
            )}

            <div className="flex gap-2">
              <button
                type="submit"
                disabled={!planTitle.trim() || planSaving}
                className="rounded-full bg-plum px-4 py-2 text-sm font-semibold text-ivory disabled:opacity-40"
              >
                {planSaving ? 'Saving…' : 'Save to Schedule'}
              </button>
              <button
                type="button"
                onClick={() => setAddingPlan(false)}
                className="rounded-full border border-border px-4 py-2 text-sm font-medium text-plum"
              >
                Cancel
              </button>
            </div>
          </div>
        </form>
      )}

      {addingRoutine && (
        <form onSubmit={submitRoutine} className="mb-6 animate-pop-in rounded-[1.75rem] border border-border bg-white p-5 shadow-soft">
          <h2 className="font-serif text-xl text-plum">Add protected routine</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-4">
            <input
              value={routineTitle}
              onChange={(e) => setRoutineTitle(e.target.value)}
              placeholder="e.g. Deep work block"
              className="rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum sm:col-span-2"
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
                aria-label="Routine start time"
                className="w-full rounded-full border border-input bg-ivory px-3 py-2 text-sm text-plum"
              />
              <span className="text-plum-soft">–</span>
              <input
                type="time"
                value={routineEnd}
                onChange={(e) => setRoutineEnd(e.target.value)}
                aria-label="Routine end time"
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

      {/* Flexible Calendar Header: Week / Month + Prev / Today / Next */}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => shiftCalendar(-1)}
            aria-label="Previous period"
            className="inline-flex size-9 items-center justify-center rounded-full border border-border bg-white text-plum hover:bg-muted"
          >
            <ChevronLeft className="size-4" />
          </button>
          <span className="min-w-44 text-center font-serif text-lg text-plum">
            {headerPeriodLabel}
          </span>
          <button
            type="button"
            onClick={() => shiftCalendar(1)}
            aria-label="Next period"
            className="inline-flex size-9 items-center justify-center rounded-full border border-border bg-white text-plum hover:bg-muted"
          >
            <ChevronRight className="size-4" />
          </button>
          <button
            type="button"
            onClick={jumpToToday}
            className="rounded-full border border-border bg-white px-3.5 py-1.5 font-rounded text-xs font-semibold text-plum hover:bg-lavender/35"
          >
            Today
          </button>
        </div>

        <div className="inline-flex gap-1 rounded-full border border-border bg-white p-1">
          <button
            type="button"
            onClick={() => setCalendarMode('week')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 font-rounded text-xs font-semibold transition-colors',
              calendarMode === 'week' ? 'bg-plum text-ivory' : 'text-plum-soft hover:text-plum',
            )}
          >
            <CalendarRange className="size-3.5" aria-hidden="true" /> 7-Day View
          </button>
          <button
            type="button"
            onClick={() => setCalendarMode('month')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-full px-3.5 py-1 font-rounded text-xs font-semibold transition-colors',
              calendarMode === 'month' ? 'bg-plum text-ivory' : 'text-plum-soft hover:text-plum',
            )}
          >
            <CalendarDays className="size-3.5" aria-hidden="true" /> Month View
          </button>
        </div>
      </div>

      {/* Week Strip OR Full Month Grid */}
      {calendarMode === 'week' ? (
        <div role="tablist" aria-label="Choose a day" className="mb-6 grid grid-cols-7 gap-1.5 sm:gap-3">
          {weekDays.map((d) => {
            const isSelected = selectedIso === d.isoDate
            const isToday = d.isoDate === todayIso
            const dayItems = eventsByDay.get(d.isoDate) ?? []
            const hasProposed = dayItems.some((ev) => ev.kind === 'proposed')
            return (
              <button
                key={d.isoDate}
                type="button"
                role="tab"
                aria-selected={isSelected}
                onClick={() => {
                  setSelectedIso(d.isoDate)
                  setPlanDate(d.isoDate)
                }}
                className={cn(
                  'flex flex-col items-center rounded-3xl border px-2 py-3 transition-all hover:-translate-y-0.5 sm:py-4',
                  isSelected
                    ? 'border-plum bg-plum text-ivory shadow-lift'
                    : isToday
                      ? 'border-lavender-deep bg-lavender/35 text-plum'
                      : 'border-border bg-white text-plum',
                )}
              >
                <span
                  className={cn(
                    'font-rounded text-xs sm:text-sm',
                    isSelected ? 'text-ivory/80' : 'text-plum-soft',
                  )}
                >
                  {d.shortDay}
                </span>
                <span className="font-serif text-2xl sm:text-3xl">{d.dateNum}</span>
                <span className="mt-1 flex h-2 gap-1" aria-label={`${dayItems.length} events`}>
                  {Array.from({ length: Math.min(dayItems.length, 4) }).map((_, dotIdx) => (
                    <span
                      key={dotIdx}
                      className={cn(
                        'size-1.5 rounded-full',
                        hasProposed && dotIdx === 0
                          ? 'bg-[#e0704f]'
                          : isSelected
                            ? 'bg-butter'
                            : 'bg-plum/35',
                      )}
                    />
                  ))}
                </span>
              </button>
            )
          })}
        </div>
      ) : (
        <div className="mb-6 rounded-3xl border border-border bg-white p-4 shadow-soft">
          <div className="mb-2 grid grid-cols-7 gap-1 text-center font-rounded text-xs text-plum-soft">
            {WEEKDAY_SHORT.map((label) => (
              <div key={label} className="py-1">
                {label}
              </div>
            ))}
          </div>
          <div className="grid grid-cols-7 gap-1.5">
            {monthCells.map((cell) => {
              const isSelected = selectedIso === cell.isoDate
              const isToday = cell.isoDate === todayIso
              const items = eventsByDay.get(cell.isoDate) ?? []
              return (
                <button
                  key={cell.isoDate}
                  type="button"
                  onClick={() => {
                    setSelectedIso(cell.isoDate)
                    setPlanDate(cell.isoDate)
                  }}
                  className={cn(
                    'flex min-h-16 flex-col justify-between rounded-2xl border p-2 text-left transition-all',
                    isSelected
                      ? 'border-plum bg-plum text-ivory shadow-soft'
                      : isToday
                        ? 'border-lavender-deep bg-lavender/30 text-plum'
                        : cell.inCurrentMonth
                          ? 'border-border/70 bg-ivory/60 text-plum hover:bg-lavender/20'
                          : 'border-transparent bg-transparent text-plum-soft/45 hover:bg-ivory/40',
                  )}
                >
                  <span className="font-serif text-sm">{cell.dateNum}</span>
                  {items.length > 0 && (
                    <span
                      className={cn(
                        'mt-1 truncate rounded-full px-1.5 py-0.5 font-rounded text-[10px] font-semibold',
                        isSelected ? 'bg-butter text-plum' : 'bg-lavender/70 text-plum',
                      )}
                    >
                      {items.length} item{items.length === 1 ? '' : 's'}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
            <div>
              <CardTitle>{selectedDayTitle}</CardTitle>
            </div>
            <div className="flex flex-wrap items-center gap-1">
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
              title="Nothing on this day yet"
              body="Click Plan event / task above to schedule something on this date, or ask Sunny to scan upcoming deadlines."
            />
          ) : (
            <ScheduleTimeline events={selectedEvents} />
          )}
        </Card>

        <div className="flex flex-col gap-4">
          {/* Smart Sunny Assistant Card */}
          <Card className={cn(hasActiveProposal ? 'bg-butter' : 'bg-white border-lavender')}>
            <div className="flex items-center justify-between gap-2">
              <span className="flex size-11 items-center justify-center rounded-2xl bg-lavender text-plum">
                <ShieldCheck className="size-5" aria-hidden="true" />
              </span>
              <div className="inline-flex gap-1 rounded-full bg-ivory p-1">
                {([7, 14] as const).map((days) => (
                  <button
                    key={days}
                    type="button"
                    onClick={() => setHorizonDays(days)}
                    className={cn(
                      'rounded-full px-2.5 py-0.5 font-rounded text-[11px] font-semibold',
                      horizonDays === days ? 'bg-plum text-ivory' : 'text-plum-soft',
                    )}
                  >
                    Next {days}d
                  </button>
                ))}
              </div>
            </div>

            <h2 className="mt-3 font-serif text-2xl text-plum">
              {hasActiveProposal
                ? 'Schedule proposal ready'
                : weeklyPlan?.nothing_to_schedule
                  ? 'All caught up'
                  : 'Sunny smart planner'}
            </h2>

            {hasActiveProposal && weeklyPlan ? (
              <>
                <p className="mt-2 text-sm leading-relaxed text-plum/85">
                  Proposed {weeklyPlan.plan.scheduled_tasks.length} block(s) across{' '}
                  {weeklyPlan.plan.week_start} to {weeklyPlan.plan.week_end}.
                  {weeklyPlan.notification_deadlines_found
                    ? ` Includes ${weeklyPlan.notification_deadlines_found} deadline(s) spotted in recent notifications.`
                    : ''}
                  {weeklyPlan.filtered_personal_count
                    ? ` Blocked ${weeklyPlan.filtered_personal_count} personal item(s).`
                    : ''}{' '}
                  {weeklyPlan.plan.pip_audit
                    ? `Pip checked ${weeklyPlan.plan.pip_audit.checked_existing_count} existing task(s) (${weeklyPlan.plan.pip_audit.duplicate_skipped_count} duplicate skipped, ${weeklyPlan.plan.pip_audit.manual_review_flagged.length} flagged for review). `
                    : ''}
                  Review on the calendar and approve to save.
                </p>

                <div className="mt-4 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={weeklyPlanLoading}
                    onClick={() => void resolveWeeklyPlan(weeklyPlan.proposal_id!, 'approve')}
                    className="inline-flex items-center gap-1.5 rounded-full bg-mint px-4 py-2 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5 disabled:opacity-50"
                  >
                    <CheckCircle2 className="size-3.5 text-[#2f7d57]" aria-hidden="true" />
                    Approve &amp; apply
                  </button>
                  <button
                    type="button"
                    disabled={weeklyPlanLoading}
                    onClick={() => void resolveWeeklyPlan(weeklyPlan.proposal_id!, 'reject')}
                    className="inline-flex items-center gap-1.5 rounded-full bg-white px-4 py-2 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5 disabled:opacity-50"
                  >
                    <XCircle className="size-3.5 text-[#c2410c]" aria-hidden="true" />
                    Reject
                  </button>
                </div>
              </>
            ) : weeklyPlan?.nothing_to_schedule ? (
              <>
                <p className="mt-2 rounded-2xl bg-ivory p-3 text-sm leading-relaxed text-plum">
                  {weeklyPlan.polite_message}
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={clearWeeklyPlan}
                    className="rounded-full border border-border bg-white px-4 py-1.5 text-xs font-medium text-plum hover:bg-muted"
                  >
                    Got it
                  </button>
                  <button
                    type="button"
                    disabled={weeklyPlanLoading}
                    onClick={() =>
                      void generateWeeklyPlan(selectedIso, { horizonDays, rolling: true })
                    }
                    className="rounded-full bg-plum px-4 py-1.5 text-xs font-semibold text-ivory disabled:opacity-50"
                  >
                    Re-check deadlines
                  </button>
                </div>
              </>
            ) : (
              <>
                <p className="mt-2 text-sm leading-relaxed text-plum-soft">
                  Sunny scans your flexible deadlines, protected routines, and last 7 days of notifications starting from your selected date.
                </p>
                <button
                  type="button"
                  disabled={weeklyPlanLoading}
                  onClick={() =>
                    void generateWeeklyPlan(selectedIso, { horizonDays, rolling: true })
                  }
                  className="mt-4 inline-flex items-center gap-2 rounded-full bg-plum px-5 py-2.5 text-xs font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5 disabled:opacity-50"
                >
                  <Sparkles className="size-3.5" aria-hidden="true" />
                  {weeklyPlanLoading ? 'Reading deadlines…' : `Plan next ${horizonDays} days`}
                </button>
              </>
            )}

            <dl className="mt-5 grid grid-cols-3 gap-2">
              <div className="rounded-2xl bg-ivory p-3">
                <dt className="font-rounded text-xs text-plum-soft">Scheduled</dt>
                <dd className="font-serif text-xl text-plum">{scheduledHours}h</dd>
              </div>
              <div className="rounded-2xl bg-ivory p-3">
                <dt className="font-rounded text-xs text-plum-soft">Routines</dt>
                <dd className="font-serif text-xl text-plum">{routines.length}</dd>
              </div>
              <div className="rounded-2xl bg-ivory p-3">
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
