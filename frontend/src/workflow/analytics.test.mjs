import assert from 'node:assert/strict'
import test from 'node:test'
import { computeActivityOverview, computeYourDaySummary } from './analytics.ts'

test('computeYourDaySummary handles loading, unavailable, and empty states honestly', () => {
  const now = new Date('2026-12-06T10:00:00')

  const loading = computeYourDaySummary([], now, null, true)
  assert.equal(loading.state, 'loading')
  assert.equal(loading.remainingToday, 0)

  const unavailable = computeYourDaySummary([], now, 'Backend offline', false)
  assert.equal(unavailable.state, 'unavailable')

  const empty = computeYourDaySummary([], now, null, false)
  assert.equal(empty.state, 'empty')
  assert.equal(empty.progressPercent, 0)
})

test('computeYourDaySummary calculates real remaining, completed today, progress, and next deadline', () => {
  const now = new Date('2026-12-06T10:00:00')
  const tasks = [
    {
      id: 't1',
      title: 'Finish lab report',
      priority: 'high',
      due: 'Today 14:00',
      done: false,
      deadline: '2026-12-06T14:00:00',
    },
    {
      id: 't2',
      title: 'Morning standup notes',
      priority: 'medium',
      due: 'Today',
      done: true,
      completedAt: '2026-12-06T09:15:00',
    },
    {
      id: 't3',
      title: 'Prepare presentation',
      priority: 'low',
      due: 'Tomorrow',
      done: false,
      deadline: '2026-12-07T16:00:00',
    },
  ]

  const summary = computeYourDaySummary(tasks, now, null, false)
  assert.equal(summary.state, 'ready')
  assert.equal(summary.remainingToday, 1)
  assert.equal(summary.completedToday, 1)
  assert.equal(summary.totalPending, 2)
  assert.equal(summary.progressPercent, 50)
  assert.equal(summary.nextDeadlineTitle, 'Finish lab report')
  assert.equal(summary.nextDeadlineDue, 'Today 14:00')
})

test('computeActivityOverview reports zero fake trend history when no completions exist', () => {
  const now = new Date('2026-12-06T12:00:00')
  const metrics = computeActivityOverview([], [], null, now)

  assert.equal(metrics.activeCount, 0)
  assert.equal(metrics.overdueCount, 0)
  assert.equal(metrics.completedThisWeekCount, 0)
  assert.equal(metrics.hasTrendHistory, false)
  assert.equal(metrics.completionTrend7d.length, 7)
  assert.equal(
    metrics.completionTrend7d.every((b) => b.count === 0),
    true,
  )
})

test('computeActivityOverview detects overdue, approaching deadlines, 7d completions, and approvals', () => {
  const now = new Date('2026-12-06T12:00:00')
  const tasks = [
    {
      id: 'overdue-1',
      title: 'Submit tax form',
      priority: 'high',
      due: 'Yesterday',
      done: false,
      deadline: '2026-12-05T17:00:00',
    },
    {
      id: 'soon-1',
      title: 'Team sync prep',
      priority: 'medium',
      due: 'Tomorrow 11:00',
      done: false,
      start: '2026-12-07T11:00:00',
      end: '2026-12-07T12:00:00',
    },
    {
      id: 'flex-1',
      title: 'Read research PDF',
      priority: 'low',
      due: 'Unscheduled',
      done: false,
    },
    {
      id: 'done-1',
      title: 'Review PR #42',
      priority: 'medium',
      due: 'Today',
      done: true,
      completedAt: '2026-12-06T10:30:00',
    },
  ]

  const notifications = [
    {
      id: 'n1',
      user_id: 'u1',
      type: 'approval_required',
      title: 'Schedule update ready',
      message: 'Approve proposed reschedule',
      read: false,
      created_at: '2026-12-06T11:00:00Z',
      metadata: {},
    },
  ]

  const weeklyPlan = {
    proposal_id: 'wp-1',
    plan: {
      week_start: '2026-12-07',
      week_end: '2026-12-13',
      scheduled_tasks: [],
      unscheduled_tasks: [],
      requires_approval: true,
      applied: false,
    },
    requires_approval: true,
    applied: false,
  }

  const metrics = computeActivityOverview(tasks, notifications, weeklyPlan, now)

  assert.equal(metrics.activeCount, 3)
  assert.equal(metrics.overdueCount, 1)
  assert.equal(metrics.overdueTasks[0].id, 'overdue-1')
  assert.equal(metrics.approachingTasks.length, 1)
  assert.equal(metrics.approachingTasks[0].id, 'soon-1')
  assert.equal(metrics.priorityCounts.high, 1)
  assert.equal(metrics.priorityCounts.medium, 1)
  assert.equal(metrics.priorityCounts.low, 1)
  assert.equal(metrics.distribution.scheduled, 1)
  assert.equal(metrics.distribution.flexible, 2)
  assert.equal(metrics.distribution.completed, 1)
  assert.equal(metrics.completedThisWeekCount, 1)
  assert.equal(metrics.hasTrendHistory, true)
  assert.equal(metrics.pendingApprovalsCount, 2)
  assert.match(metrics.insightText, /past due/i)
})
