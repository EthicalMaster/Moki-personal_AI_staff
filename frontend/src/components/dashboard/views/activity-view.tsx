'use client'

import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  Clock,
  Info,
  ListTodo,
  Sparkles,
} from 'lucide-react'
import { agentById } from '@/lib/moki-data'
import { cn } from '@/lib/utils'
import { computeActivityOverview } from '@/workflow/analytics'
import { useMoki } from '../moki-store'
import { AgentAvatar, Card, PageHeader } from '../shared'

export function ActivityView() {
  const {
    tasks,
    activities,
    notifications,
    weeklyPlan,
    workspaceError,
    workspaceLoading,
    refreshWorkspace,
    setView,
  } = useMoki()

  const metrics = computeActivityOverview(tasks, notifications, weeklyPlan, new Date())
  const approvalNotifs = notifications.filter((n) => !n.read && n.type === 'approval_required')
  const totalPriority =
    metrics.priorityCounts.high + metrics.priorityCounts.medium + metrics.priorityCounts.low
  const maxTrend = Math.max(1, ...metrics.completionTrend7d.map((b) => b.count))

  const hasAttention =
    metrics.overdueTasks.length > 0 ||
    metrics.approachingTasks.length > 0 ||
    metrics.pendingApprovalsCount > 0

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Activity & Overview"
        title="Your workspace pulse."
        description="Live task metrics, deadline attention, approval status, and real actions performed by your crew."
        action={
          <button
            type="button"
            onClick={() => setView('chat')}
            className="inline-flex items-center gap-2 rounded-full bg-plum px-5 py-2.5 text-sm font-medium text-ivory transition-transform hover:scale-[1.01]"
          >
            Ask Moki
            <ArrowRight className="size-4" aria-hidden="true" />
          </button>
        }
      />

      {workspaceError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-rose-200 bg-rose-50 px-5 py-3.5 text-sm text-rose-900"
        >
          <span>Workspace metrics could not load: {workspaceError}</span>
          <button
            type="button"
            onClick={() => void refreshWorkspace()}
            className="rounded-full bg-rose-900 px-3.5 py-1 text-xs font-medium text-white"
          >
            Retry
          </button>
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
              Active tasks
            </span>
            <span className="flex size-8 items-center justify-center rounded-xl bg-mint text-plum">
              <ListTodo className="size-4" aria-hidden="true" />
            </span>
          </div>
          <p className="mt-2 font-serif text-3xl text-plum">
            {workspaceLoading && tasks.length === 0 ? '—' : metrics.activeCount}
          </p>
          <p className="mt-1 text-xs text-plum-soft">
            {metrics.distribution.scheduled} scheduled · {metrics.distribution.flexible} flexible
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
              Due today
            </span>
            <span className="flex size-8 items-center justify-center rounded-xl bg-butter text-plum">
              <CalendarClock className="size-4" aria-hidden="true" />
            </span>
          </div>
          <p className="mt-2 font-serif text-3xl text-plum">
            {workspaceLoading && tasks.length === 0 ? '—' : metrics.dueTodayCount}
          </p>
          <p className="mt-1 text-xs text-plum-soft">
            {metrics.approachingTasks.length} due within 48 hours
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
              Overdue
            </span>
            <span
              className={cn(
                'flex size-8 items-center justify-center rounded-xl text-plum',
                metrics.overdueCount > 0 ? 'bg-peach' : 'bg-ivory',
              )}
            >
              <AlertTriangle className="size-4" aria-hidden="true" />
            </span>
          </div>
          <p className="mt-2 font-serif text-3xl text-plum">
            {workspaceLoading && tasks.length === 0 ? '—' : metrics.overdueCount}
          </p>
          <p className="mt-1 text-xs text-plum-soft">
            {metrics.pendingApprovalsCount > 0
              ? `${metrics.pendingApprovalsCount} pending approval`
              : 'No missed approvals'}
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
              Completed (7d)
            </span>
            <span className="flex size-8 items-center justify-center rounded-xl bg-lavender text-plum">
              <CheckCircle2 className="size-4" aria-hidden="true" />
            </span>
          </div>
          <p className="mt-2 font-serif text-3xl text-plum">
            {workspaceLoading && tasks.length === 0 ? '—' : metrics.completedThisWeekCount}
          </p>
          <p className="mt-1 text-xs text-plum-soft">
            {metrics.distribution.completed} total marked done
          </p>
        </Card>
      </div>

      {/* Moki Insight */}
      <Card className="border-lavender bg-white/95 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3.5">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-2xl bg-lavender text-plum">
              <Sparkles className="size-5" aria-hidden="true" />
            </span>
            <div>
              <p className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                Moki Insight
              </p>
              <p className="mt-0.5 text-sm font-medium text-plum">{metrics.insightText}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setView('tasks')}
              className="rounded-full border border-border bg-ivory px-3.5 py-1.5 text-xs font-medium text-plum hover:bg-lavender/30"
            >
              Manage tasks
            </button>
            <button
              type="button"
              onClick={() => setView('schedule')}
              className="rounded-full border border-border bg-ivory px-3.5 py-1.5 text-xs font-medium text-plum hover:bg-lavender/30"
            >
              Open schedule
            </button>
          </div>
        </div>
      </Card>

      {/* Analytics Grid */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Priority & Distribution */}
        <Card className="p-6">
          <h2 className="font-serif text-xl text-plum">Workload &amp; priority mix</h2>
          <p className="mt-1 text-xs text-plum-soft">
            Breakdown of active workspace tasks by priority and scheduling mode.
          </p>

          <div className="mt-5 space-y-3.5">
            {[
              { label: 'High priority', count: metrics.priorityCounts.high, tone: 'bg-peach' },
              { label: 'Medium priority', count: metrics.priorityCounts.medium, tone: 'bg-butter' },
              { label: 'Low priority', count: metrics.priorityCounts.low, tone: 'bg-mint' },
            ].map((row) => {
              const pct = totalPriority > 0 ? Math.round((row.count / totalPriority) * 100) : 0
              return (
                <div key={row.label}>
                  <div className="flex items-center justify-between text-xs font-medium text-plum">
                    <span>{row.label}</span>
                    <span className="font-rounded text-plum-soft">
                      {row.count} ({pct}%)
                    </span>
                  </div>
                  <div className="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-ivory">
                    <div
                      className={cn('h-full rounded-full transition-all duration-300', row.tone)}
                      style={{ width: `${row.count > 0 ? Math.max(6, pct) : 0}%` }}
                    />
                  </div>
                </div>
              )
            })}
          </div>

          <div className="mt-6 grid grid-cols-3 gap-2.5 border-t border-border/70 pt-4">
            <div className="rounded-2xl bg-ivory p-3">
              <p className="font-rounded text-[11px] uppercase tracking-wider text-plum-soft">
                Scheduled
              </p>
              <p className="mt-1 font-serif text-xl text-plum">{metrics.distribution.scheduled}</p>
            </div>
            <div className="rounded-2xl bg-ivory p-3">
              <p className="font-rounded text-[11px] uppercase tracking-wider text-plum-soft">
                Flexible
              </p>
              <p className="mt-1 font-serif text-xl text-plum">{metrics.distribution.flexible}</p>
            </div>
            <div className="rounded-2xl bg-ivory p-3">
              <p className="font-rounded text-[11px] uppercase tracking-wider text-plum-soft">
                Done
              </p>
              <p className="mt-1 font-serif text-xl text-plum">{metrics.distribution.completed}</p>
            </div>
          </div>
        </Card>

        {/* 7-Day Completions & Deadlines */}
        <Card className="p-6">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="font-serif text-xl text-plum">7-day completion trend</h2>
              <p className="mt-1 text-xs text-plum-soft">
                Measured strictly from recorded task completion timestamps.
              </p>
            </div>
          </div>

          <div className="mt-5 grid grid-cols-7 items-end gap-2 rounded-2xl bg-ivory/80 p-4">
            {metrics.completionTrend7d.map((bucket) => {
              const heightPct = bucket.count > 0 ? Math.max(18, Math.round((bucket.count / maxTrend) * 100)) : 6
              return (
                <div key={bucket.isoDate} className="flex flex-col items-center gap-1.5">
                  <span className="font-rounded text-[11px] font-medium text-plum-soft">
                    {bucket.count}
                  </span>
                  <div className="flex h-20 w-full items-end justify-center">
                    <div
                      title={`${bucket.isoDate}: ${bucket.count} completed`}
                      className={cn(
                        'w-full max-w-6 rounded-t-lg transition-all duration-300',
                        bucket.count > 0 ? 'bg-plum' : 'bg-border/70',
                      )}
                      style={{ height: `${heightPct}%` }}
                    />
                  </div>
                  <span className="font-rounded text-[11px] text-plum-soft">{bucket.label}</span>
                </div>
              )
            })}
          </div>

          <p className="mt-3 flex items-start gap-2 text-xs text-plum-soft">
            <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
            <span>
              {metrics.hasTrendHistory
                ? 'Reflects tasks completed in the active workspace session (in-memory task store resets on server restart).'
                : 'No timestamped completions recorded in the last 7 days yet. Complete a task in My Tasks to see live bars update.'}
            </span>
          </p>

          <div className="mt-5 border-t border-border/70 pt-4">
            <p className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
              Upcoming deadlines
            </p>
            {metrics.upcomingDeadlines.length === 0 ? (
              <p className="mt-2 text-xs text-plum-soft">No dated deadlines on active tasks.</p>
            ) : (
              <ul className="mt-2.5 space-y-2">
                {metrics.upcomingDeadlines.slice(0, 4).map((t) => (
                  <li
                    key={t.id}
                    className="flex items-center justify-between gap-2 rounded-xl bg-ivory/70 px-3 py-2 text-xs"
                  >
                    <span className="truncate font-medium text-plum">{t.title}</span>
                    <span className="shrink-0 font-rounded text-plum-soft">{t.due}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      </div>

      {/* Attention Required + Crew Feed */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-6">
          <h2 className="font-serif text-xl text-plum">Attention required</h2>
          <p className="mt-1 text-xs text-plum-soft">
            Overdue tasks, deadlines within 48 hours, and pending schedule approvals.
          </p>

          {!hasAttention ? (
            <div className="mt-5 rounded-2xl bg-ivory p-5 text-sm text-plum-soft">
              Nothing overdue or waiting on your approval right now.
            </div>
          ) : (
            <div className="mt-4 space-y-3">
              {weeklyPlan && !weeklyPlan.applied && (
                <div className="flex items-center justify-between gap-3 rounded-2xl border border-butter bg-butter/40 p-3.5">
                  <div>
                    <p className="text-sm font-semibold text-plum">
                      Sunny weekly plan awaiting approval
                    </p>
                    <p className="text-xs text-plum-soft">
                      {weeklyPlan.plan.scheduled_tasks.length} scheduled block
                      {weeklyPlan.plan.scheduled_tasks.length === 1 ? '' : 's'} ready for review
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setView('schedule')}
                    className="shrink-0 rounded-full bg-plum px-3.5 py-1.5 text-xs font-medium text-ivory"
                  >
                    Review
                  </button>
                </div>
              )}

              {approvalNotifs.map((n) => (
                <div
                  key={n.id}
                  className="rounded-2xl border border-lavender bg-lavender/25 p-3.5"
                >
                  <p className="text-sm font-semibold text-plum">{n.title}</p>
                  <p className="mt-0.5 text-xs text-plum-soft">{n.message}</p>
                </div>
              ))}

              {metrics.overdueTasks.map((t) => (
                <div
                  key={t.id}
                  className="flex items-center justify-between gap-3 rounded-2xl border border-peach bg-peach/25 p-3.5"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-plum">{t.title}</p>
                    <p className="text-xs text-rose-900">Overdue · {t.due}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setView('tasks')}
                    className="shrink-0 rounded-full border border-plum/20 bg-white px-3 py-1 text-xs font-medium text-plum"
                  >
                    Open
                  </button>
                </div>
              ))}

              {metrics.approachingTasks
                .filter((t) => !metrics.overdueTasks.some((o) => o.id === t.id))
                .slice(0, 4)
                .map((t) => (
                  <div
                    key={t.id}
                    className="flex items-center justify-between gap-3 rounded-2xl border border-border bg-ivory/70 p-3.5"
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <Clock className="size-4 shrink-0 text-plum-soft" aria-hidden="true" />
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-plum">{t.title}</p>
                        <p className="text-xs text-plum-soft">Due {t.due}</p>
                      </div>
                    </div>
                    <span className="shrink-0 rounded-full bg-white px-2.5 py-0.5 font-rounded text-[11px] capitalize text-plum">
                      {t.priority}
                    </span>
                  </div>
                ))}
            </div>
          )}
        </Card>

        <Card className="p-6">
          <h2 className="font-serif text-xl text-plum">Live crew log</h2>
          <p className="mt-1 text-xs text-plum-soft">
            Real actions performed by Scout, Sunny, Pip, and Echo in your workspace.
          </p>

          {activities.length === 0 ? (
            <div className="mt-5 flex flex-col items-start gap-3 rounded-2xl bg-ivory p-5">
              <div className="flex items-center gap-2 text-sm font-medium text-plum">
                <Activity className="size-4 text-plum-soft" aria-hidden="true" />
                No crew actions logged yet
              </div>
              <p className="text-xs text-plum-soft">
                Ask Moki anything in chat — or create tasks and weekly plans — to see real actions recorded here.
              </p>
              <button
                type="button"
                onClick={() => setView('chat')}
                className="rounded-full bg-plum px-4 py-2 text-xs font-semibold text-ivory"
              >
                Open Ask Moki
              </button>
            </div>
          ) : (
            <ol className="relative mt-5">
              {activities.map((item, i) => {
                const agent = agentById(item.agent)
                return (
                  <li key={item.id} className="relative flex gap-3.5 pb-5 last:pb-0">
                    {i < activities.length - 1 && (
                      <span
                        aria-hidden="true"
                        className="absolute left-5 top-11 h-[calc(100%-2.75rem)] w-px bg-border"
                      />
                    )}
                    <AgentAvatar id={item.agent} />
                    <div className="min-w-0 flex-1 pt-0.5">
                      <p className="text-sm text-plum">
                        <span className="font-semibold">{agent.nickname}</span>{' '}
                        {item.text.charAt(0).toLowerCase() + item.text.slice(1)}
                      </p>
                      <p className="mt-0.5 font-rounded text-xs text-plum-soft">
                        {agent.name} · {item.time}
                      </p>
                    </div>
                  </li>
                )
              })}
            </ol>
          )}
        </Card>
      </div>
    </div>
  )
}
