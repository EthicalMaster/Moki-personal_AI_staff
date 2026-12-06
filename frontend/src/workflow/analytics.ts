import type { NotificationItem, SunnyWeeklyPlanResponse } from './types.ts'

export type AnalyticsTask = {
  id: string
  title: string
  priority: 'high' | 'medium' | 'low'
  due: string
  done: boolean
  start?: string | null
  end?: string | null
  deadline?: string | null
  taskType?: 'fixed' | 'flexible'
  completedAt?: string | null
}

export type YourDaySummary = {
  state: 'loading' | 'unavailable' | 'empty' | 'ready'
  remainingToday: number
  completedToday: number
  totalPending: number
  nextDeadlineTitle: string | null
  nextDeadlineDue: string | null
  progressPercent: number
}

export type CompletionDayBucket = {
  isoDate: string
  label: string
  count: number
}

export type ActivityOverviewMetrics = {
  activeCount: number
  dueTodayCount: number
  overdueCount: number
  completedThisWeekCount: number
  priorityCounts: { high: number; medium: number; low: number }
  distribution: { scheduled: number; flexible: number; completed: number }
  completionTrend7d: CompletionDayBucket[]
  hasTrendHistory: boolean
  overdueTasks: AnalyticsTask[]
  approachingTasks: AnalyticsTask[]
  upcomingDeadlines: AnalyticsTask[]
  pendingApprovalsCount: number
  insightText: string
}

function toLocalDateKey(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

function parseTimestamp(iso?: string | null): Date | null {
  if (!iso) return null
  const dt = new Date(iso)
  return Number.isNaN(dt.getTime()) ? null : dt
}

function getEffectiveDueDate(task: AnalyticsTask): Date | null {
  return parseTimestamp(task.deadline) ?? parseTimestamp(task.start) ?? parseTimestamp(task.end)
}

function isTaskDueToday(task: AnalyticsTask, todayKey: string): boolean {
  const effective = getEffectiveDueDate(task)
  if (effective) {
    return toLocalDateKey(effective) === todayKey
  }
  return task.due.trim().toLowerCase() === 'today'
}

function isTaskCompletedOnDate(task: AnalyticsTask, dateKey: string): boolean {
  if (!task.done) return false
  const doneAt = parseTimestamp(task.completedAt)
  if (!doneAt) return false
  return toLocalDateKey(doneAt) === dateKey
}

export function computeYourDaySummary(
  tasks: AnalyticsTask[],
  now: Date,
  workspaceError: string | null,
  workspaceLoading: boolean,
): YourDaySummary {
  if (workspaceLoading && tasks.length === 0) {
    return {
      state: 'loading',
      remainingToday: 0,
      completedToday: 0,
      totalPending: 0,
      nextDeadlineTitle: null,
      nextDeadlineDue: null,
      progressPercent: 0,
    }
  }

  if (workspaceError) {
    return {
      state: 'unavailable',
      remainingToday: 0,
      completedToday: 0,
      totalPending: 0,
      nextDeadlineTitle: null,
      nextDeadlineDue: null,
      progressPercent: 0,
    }
  }

  if (tasks.length === 0) {
    return {
      state: 'empty',
      remainingToday: 0,
      completedToday: 0,
      totalPending: 0,
      nextDeadlineTitle: null,
      nextDeadlineDue: null,
      progressPercent: 0,
    }
  }

  const todayKey = toLocalDateKey(now)
  const pending = tasks.filter((t) => !t.done)
  const dueTodayPending = pending.filter((t) => isTaskDueToday(t, todayKey))
  const completedToday = tasks.filter((t) => isTaskCompletedOnDate(t, todayKey)).length

  const remainingToday = dueTodayPending.length > 0 ? dueTodayPending.length : pending.length
  const totalDayRelevant = remainingToday + completedToday
  const progressPercent =
    totalDayRelevant > 0
      ? Math.round((completedToday / totalDayRelevant) * 100)
      : tasks.length > 0 && pending.length === 0
        ? 100
        : 0

  const datedPending = pending
    .map((t) => ({ task: t, dt: getEffectiveDueDate(t) }))
    .filter((item): item is { task: AnalyticsTask; dt: Date } => item.dt !== null)
    .sort((a, b) => a.dt.getTime() - b.dt.getTime())

  const nextTask = datedPending[0]?.task ?? dueTodayPending[0] ?? pending[0] ?? null

  return {
    state: 'ready',
    remainingToday,
    completedToday,
    totalPending: pending.length,
    nextDeadlineTitle: nextTask ? nextTask.title : null,
    nextDeadlineDue: nextTask ? nextTask.due : null,
    progressPercent,
  }
}

export function computeActivityOverview(
  tasks: AnalyticsTask[],
  notifications: NotificationItem[],
  weeklyPlan: SunnyWeeklyPlanResponse | null,
  now: Date,
): ActivityOverviewMetrics {
  const todayKey = toLocalDateKey(now)
  const nowMs = now.getTime()
  const horizon48hMs = nowMs + 48 * 60 * 60 * 1000
  const sevenDaysAgo = new Date(now)
  sevenDaysAgo.setHours(0, 0, 0, 0)
  sevenDaysAgo.setDate(sevenDaysAgo.getDate() - 6)

  const pending = tasks.filter((t) => !t.done)
  const completed = tasks.filter((t) => t.done)

  const dueTodayTasks = pending.filter((t) => isTaskDueToday(t, todayKey))

  const overdueTasks = pending.filter((t) => {
    const dt = parseTimestamp(t.deadline) ?? parseTimestamp(t.end)
    return dt !== null && dt.getTime() < nowMs
  })

  const approachingTasks = pending.filter((t) => {
    const dt = getEffectiveDueDate(t)
    return dt !== null && dt.getTime() >= nowMs && dt.getTime() <= horizon48hMs
  })

  const upcomingDeadlines = pending
    .map((t) => ({ task: t, dt: getEffectiveDueDate(t) }))
    .filter((item): item is { task: AnalyticsTask; dt: Date } => item.dt !== null)
    .sort((a, b) => a.dt.getTime() - b.dt.getTime())
    .slice(0, 6)
    .map((item) => item.task)

  const completedThisWeekCount = completed.filter((t) => {
    const dt = parseTimestamp(t.completedAt)
    return dt !== null && dt.getTime() >= sevenDaysAgo.getTime()
  }).length

  const priorityCounts = {
    high: pending.filter((t) => t.priority === 'high').length,
    medium: pending.filter((t) => t.priority === 'medium').length,
    low: pending.filter((t) => t.priority === 'low').length,
  }

  const distribution = {
    scheduled: pending.filter((t) => Boolean(t.start && t.end)).length,
    flexible: pending.filter((t) => !t.start || !t.end).length,
    completed: completed.length,
  }

  const completionTrend7d: CompletionDayBucket[] = []
  let hasTrendHistory = false
  for (let offset = 6; offset >= 0; offset -= 1) {
    const day = new Date(now)
    day.setHours(0, 0, 0, 0)
    day.setDate(day.getDate() - offset)
    const key = toLocalDateKey(day)
    const count = completed.filter((t) => isTaskCompletedOnDate(t, key)).length
    if (count > 0) hasTrendHistory = true
    completionTrend7d.push({
      isoDate: key,
      label: day.toLocaleDateString('en-US', { weekday: 'short' }),
      count,
    })
  }

  const unreadApprovalNotifs = notifications.filter(
    (n) => !n.read && n.type === 'approval_required',
  ).length
  const pendingApprovalsCount =
    unreadApprovalNotifs + (weeklyPlan && !weeklyPlan.applied ? 1 : 0)

  let insightText: string
  if (tasks.length === 0) {
    insightText = 'Your task list is empty right now. Add a task or ask Moki to plan your next block.'
  } else if (overdueTasks.length > 0) {
    insightText = `${overdueTasks.length} task${overdueTasks.length === 1 ? ' is' : 's are'} past due and ${priorityCounts.high} active task${priorityCounts.high === 1 ? ' is' : 's are'} high priority. Consider letting Sunny re-slot today's blocks.`
  } else if (approachingTasks.length > 0 || priorityCounts.high > 0) {
    insightText = `You have ${pending.length} active task${pending.length === 1 ? '' : 's'} (${priorityCounts.high} high priority) and ${approachingTasks.length} due within 48 hours.`
  } else if (completedThisWeekCount > 0 && pending.length === 0) {
    insightText = `All caught up! You completed ${completedThisWeekCount} task${completedThisWeekCount === 1 ? '' : 's'} in this session.`
  } else {
    insightText = `${pending.length} active task${pending.length === 1 ? '' : 's'} in your workspace (${distribution.scheduled} scheduled, ${distribution.flexible} flexible).`
  }

  return {
    activeCount: pending.length,
    dueTodayCount: dueTodayTasks.length,
    overdueCount: overdueTasks.length,
    completedThisWeekCount,
    priorityCounts,
    distribution,
    completionTrend7d,
    hasTrendHistory,
    overdueTasks,
    approachingTasks,
    upcomingDeadlines,
    pendingApprovalsCount,
    insightText,
  }
}
