'use client'

import Link from 'next/link'
import { useMemo, useState } from 'react'
import { ArrowRight, CalendarDays, CheckCircle2, Hourglass, PartyPopper, Plus, RotateCcw, Sparkles, TriangleAlert } from 'lucide-react'
import { MokiCompanion } from '@/components/moki-companion'
import { agents, type ScheduleEvent } from '@/lib/moki-data'
import { useMoki } from '../moki-store'
import { AskMokiInput } from '../ask-moki-input'
import { Card, CardTitle, EmptyState } from '../shared'
import { TaskCard } from '../task-card'
import { AddTaskForm } from '../add-task-form'
import { AgentStatusCard } from '../agent-status-card'
import { ScheduleTimeline } from '../schedule-timeline'

function greeting(hour: number) {
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

function formatClock(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

export function OverviewView() {
  const { authUser, profile, tasks, routines, activities, thinking, workspaceError, refreshWorkspace, refreshProgression, setView, sendMessage, mokiCosmetics } = useMoki()
  const [adding, setAdding] = useState(false)
  const [now] = useState(() => new Date())

  const firstName =
    profile?.display_name?.trim().split(' ')[0] ||
    authUser?.name?.trim().split(' ')[0] ||
    null

  const done = tasks.filter((t) => t.done).length
  const pending = tasks.filter((t) => !t.done)
  const deadlines = pending.filter((t) => t.priority === 'high' || t.due.startsWith('Today')).length
  const progress = tasks.length ? Math.round((done / tasks.length) * 100) : 0

  const todaySchedule = useMemo<ScheduleEvent[]>(() => {
    const todayKey = now.toISOString().slice(0, 10)
    const weekdayName = now.toLocaleDateString('en-US', { weekday: 'long' }).toLowerCase()

    const routineEvents: ScheduleEvent[] = routines
      .filter((r) => r.days.some((d) => d.toLowerCase() === weekdayName))
      .map((r) => ({
        id: r.id,
        time: r.start_time,
        end: r.end_time,
        title: r.title,
        place: 'Protected routine',
        tone: 'butter' as const,
      }))

    const taskEvents: ScheduleEvent[] = tasks
      .filter((t) => !t.done && t.start && t.end && t.start.slice(0, 10) === todayKey)
      .map((t) => ({
        id: t.id,
        time: formatClock(t.start!),
        end: formatClock(t.end!),
        title: t.title,
        place: t.priority === 'high' ? 'High priority' : 'Scheduled task',
        tone: t.agent === 'task' ? ('mint' as const) : ('lavender' as const),
      }))

    return [...routineEvents, ...taskEvents].sort((a, b) => a.time.localeCompare(b.time))
  }, [now, routines, tasks])

  const stats = [
    { label: 'Tasks completed', value: done, icon: CheckCircle2, tone: 'bg-lavender' },
    { label: 'Pending tasks', value: pending.length, icon: Hourglass, tone: 'bg-butter' },
    { label: 'Upcoming deadlines', value: deadlines, icon: TriangleAlert, tone: 'bg-peach' },
    { label: 'Events today', value: todaySchedule.length, icon: CalendarDays, tone: 'bg-mint' },
  ]

  const dateLabel = now.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })

  return (
    <div className="flex flex-col gap-6">
      {workspaceError && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-destructive/30 bg-peach/40 px-4 py-3 text-sm text-plum">
          <span>Unable to sync workspace with backend: {workspaceError}</span>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                void refreshWorkspace()
                void refreshProgression()
              }}
              className="inline-flex items-center gap-1.5 rounded-full bg-plum px-3.5 py-1.5 font-rounded text-xs font-semibold text-ivory hover:opacity-90"
            >
              <RotateCcw className="size-3.5" aria-hidden="true" />
              Wake &amp; Retry
            </button>
            <Link
              href="/status"
              className="rounded-full border border-plum/20 bg-white px-3.5 py-1.5 font-rounded text-xs font-medium text-plum hover:bg-ivory"
            >
              System Status
            </Link>
          </div>
        </div>
      )}

      <section className="relative overflow-hidden rounded-[2rem] bg-lavender p-6 sm:p-8">
        <div aria-hidden="true" className="absolute -right-10 -top-10 size-48 rounded-full bg-blush/70" />
        <div aria-hidden="true" className="absolute -bottom-16 right-24 size-40 rounded-full bg-butter/70" />
        <div className="relative flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
            <div className="hidden shrink-0 sm:block">
              <MokiCompanion
                expression={thinking !== null ? 'thinking' : 'idle'}
                size="md"
                customisationSlots={mokiCosmetics}
                label={thinking !== null ? 'Moki coordinating your crew' : 'Moki ready in your workspace'}
              />
            </div>
            <div>
              <p className="font-rounded text-sm text-plum-soft" suppressHydrationWarning>
                {dateLabel} · {greeting(now.getHours())}
              </p>
              <h1 className="mt-1.5 max-w-xl text-balance font-serif text-4xl font-medium leading-tight tracking-tight text-plum sm:text-5xl">
                {firstName ? `Hey ${firstName}! Ready to make today easier?` : 'Hey there! Ready to make today easier?'}
              </h1>
              <p className="mt-2.5 max-w-lg text-plum/75">
                {tasks.length === 0
                  ? 'Your workspace is clear. Pick a quick crew proposal below, add a task, or ask Moki anything.'
                  : `You have ${pending.length} pending ${pending.length === 1 ? 'task' : 'tasks'} and ${done} completed.`}
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                {[
                  { label: 'Plan my day with Sunny', prompt: 'Help me plan my schedule for today around my priorities.' },
                  { label: 'Extract tasks with Pip', prompt: '/pip Review my top priorities for today and suggest what to tackle first.' },
                  { label: 'Research brief with Scout', prompt: '/scout Gather concise background notes on my current focus.' },
                ].map((chip) => (
                  <button
                    key={chip.label}
                    type="button"
                    disabled={!!thinking}
                    onClick={() => {
                      sendMessage(chip.prompt)
                      setView('chat')
                    }}
                    className="inline-flex items-center gap-1.5 rounded-full border border-plum/15 bg-white/85 px-3 py-1.5 font-rounded text-xs font-medium text-plum shadow-xs transition-transform hover:-translate-y-0.5 hover:bg-white disabled:opacity-50"
                  >
                    <Sparkles className="size-3 text-plum-soft" aria-hidden="true" />
                    {chip.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <div className="w-full shrink-0 rounded-3xl bg-white/80 p-4 backdrop-blur lg:w-64">
            <div className="flex items-baseline justify-between">
              <span className="font-rounded text-sm text-plum-soft">Today&apos;s progress</span>
              <span className="font-serif text-2xl text-plum">{progress}%</span>
            </div>
            <div
              className="mt-3 h-3 overflow-hidden rounded-full bg-plum/10"
              role="progressbar"
              aria-valuenow={progress}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Tasks completed today"
            >
              <div className="h-full rounded-full bg-plum transition-all duration-700" style={{ width: `${progress}%` }} />
            </div>
          </div>
        </div>
      </section>

      <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="Daily overview">
        {stats.map(({ label, value, icon: Icon, tone }) => (
          <li key={label} className="group rounded-[1.5rem] border border-border bg-white p-4 shadow-soft transition-transform hover:-translate-y-0.5 sm:p-5">
            <span className={`flex size-10 items-center justify-center rounded-2xl ${tone} transition-transform group-hover:rotate-6`}>
              <Icon className="size-5 text-plum" aria-hidden="true" />
            </span>
            <p className="mt-4 font-serif text-4xl text-plum">{value}</p>
            <p className="font-rounded text-sm text-plum-soft">{label}</p>
          </li>
        ))}
      </ul>

      <Card className="bg-[#fffaf0]">
        <CardTitle>Ask Moki</CardTitle>
        <AskMokiInput
          disabled={!!thinking}
          onSend={(text) => {
            sendMessage(text)
            setView('chat')
          }}
        />
      </Card>

      <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardTitle
            action={
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setAdding((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-full bg-mint px-3 py-1.5 text-sm font-medium text-plum transition-transform hover:-translate-y-0.5"
                >
                  <Plus className="size-4" aria-hidden="true" /> New
                </button>
                <button
                  type="button"
                  onClick={() => setView('tasks')}
                  className="inline-flex items-center gap-1 text-sm font-medium text-plum-soft hover:text-plum"
                >
                  All <ArrowRight className="size-4" aria-hidden="true" />
                </button>
              </div>
            }
          >
            Upcoming tasks
          </CardTitle>
          <div className="flex flex-col gap-3">
            {adding && <AddTaskForm onDone={() => setAdding(false)} />}
            {pending.length === 0 ? (
              <EmptyState
                icon={PartyPopper}
                tone="bg-mint"
                title="Your plate is clear!"
                body="No pending tasks yet. Add one above or ask Pip to schedule something."
              />
            ) : (
              pending.slice(0, 4).map((t) => <TaskCard key={t.id} task={t} compact />)
            )}
          </div>
        </Card>

        <Card>
          <CardTitle
            action={
              <button
                type="button"
                onClick={() => setView('schedule')}
                className="inline-flex items-center gap-1 text-sm font-medium text-plum-soft hover:text-plum"
              >
                Week <ArrowRight className="size-4" aria-hidden="true" />
              </button>
            }
          >
            Today&apos;s schedule
          </CardTitle>
          {todaySchedule.length === 0 ? (
            <EmptyState
              icon={CalendarDays}
              tone="bg-butter"
              title="Open calendar today"
              body="No scheduled blocks for today yet. Add routines or build a week plan in My Schedule."
            />
          ) : (
            <ScheduleTimeline events={todaySchedule} />
          )}
        </Card>
      </div>

      <section aria-labelledby="agent-activity">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="agent-activity" className="font-serif text-2xl text-plum">
            Agent activity
          </h2>
          <button
            type="button"
            onClick={() => setView('agents')}
            className="inline-flex items-center gap-1 text-sm font-medium text-plum-soft hover:text-plum"
          >
            Meet the crew <ArrowRight className="size-4" aria-hidden="true" />
          </button>
        </div>
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {agents.map((a) => {
            const agentActivities = activities.filter((item) => item.agent === a.id)
            const latest = agentActivities[0]?.text
            const isWorking = Boolean(thinking?.includes(a.id))
            return (
              <li key={a.id}>
                <AgentStatusCard
                  agent={a}
                  isWorking={isWorking}
                  statusText={latest}
                  activityCount={agentActivities.length}
                />
              </li>
            )
          })}
        </ul>
      </section>
    </div>
  )
}
