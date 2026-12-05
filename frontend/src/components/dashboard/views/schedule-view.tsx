'use client'

import { useMemo, useState } from 'react'
import { CalendarDays, CheckCircle2, Plus, ShieldCheck, Sparkles, Trash2, XCircle } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { ScheduleEvent } from '@/lib/moki-data'
import { useMoki } from '../moki-store'
import { Card, CardTitle, EmptyState, PageHeader } from '../shared'
import { ScheduleTimeline } from '../schedule-timeline'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

function getCurrentWeekDays(anchor: Date) {
  const dayOfWeek = anchor.getDay() // 0 = Sun, 1 = Mon ...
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
    tasks,
    routines,
    weeklyPlan,
    weeklyPlanLoading,
    generateWeeklyPlan,
    resolveWeeklyPlan,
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
  const [addingRoutine, setAddingRoutine] = useState(false)
  const [routineTitle, setRoutineTitle] = useState('')
  const [routineDay, setRoutineDay] = useState(WEEKDAYS[todayIdx] ?? 'Monday')
  const [routineStart, setRoutineStart] = useState('09:00')
  const [routineEnd, setRoutineEnd] = useState('11:00')
  const [routineSaving, setRoutineSaving] = useState(false)

  const eventsByDay = useMemo(() => {
    const map = new Map<string, ScheduleEvent[]>()
    for (const day of weekDays) {
      const dayEvents: ScheduleEvent[] = []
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
            place: t.priority === 'high' ? 'High priority task' : 'Scheduled task',
            tone: 'mint',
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
              place: 'Sunny weekly proposal · awaiting approval',
              tone: 'lavender',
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
  const selectedEvents = eventsByDay.get(selectedDay.isoDate) ?? []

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

  return (
    <div>
      <PageHeader
        eyebrow="My Schedule"
        title="A week with room to breathe."
        description="Sunny plans around your protected routines and flexible tasks, waiting for your approval before applying."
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
          const dayCount = (eventsByDay.get(d.isoDate) ?? []).length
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
              <span className="mt-1 flex h-2 gap-1" aria-label={`${dayCount} events`}>
                {Array.from({ length: Math.min(dayCount, 4) }).map((_, dotIdx) => (
                  <span
                    key={dotIdx}
                    className={cn('size-1.5 rounded-full', selected === i ? 'bg-butter' : 'bg-plum/30')}
                  />
                ))}
              </span>
            </button>
          )
        })}
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.5fr_1fr]">
        <Card>
          <CardTitle>
            {selectedDay.fullDay}, {selectedDay.monthDay}
          </CardTitle>
          {selectedEvents.length === 0 ? (
            <EmptyState
              icon={CalendarDays}
              tone="bg-butter"
              title="Nothing scheduled yet"
              body="Add flexible tasks in My Tasks and click Generate week plan to let Sunny find open slots."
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
                ? `Proposed ${weeklyPlan.plan.scheduled_tasks.length} scheduled task(s) across ${weeklyPlan.plan.week_start} to ${weeklyPlan.plan.week_end}. Review and approve to save.`
                : routines.length > 0
                  ? `${routines.length} protected routine(s) configured. Sunny keeps those blocks untouched.`
                  : 'No protected routines yet. Add routines or flexible tasks, then generate your weekly plan.'}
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
                <dt className="font-rounded text-xs text-plum-soft">Unscheduled</dt>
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
