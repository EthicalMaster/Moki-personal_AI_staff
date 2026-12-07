'use client'

import { useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  Check,
  CheckCircle2,
  Clock,
  Coins,
  Copy,
  Flame,
  Gift,
  Info,
  ListTodo,
  Play,
  Shield,
  Sparkles,
  Square,
  Timer,
  Trophy,
} from 'lucide-react'
import { agentById } from '@/lib/moki-data'
import { cn } from '@/lib/utils'
import { computeActivityOverview } from '@/workflow/analytics'
import type { SpinPrizeResponse } from '@/workflow/types'
import { useMoki } from '../moki-store'
import { AgentAvatar, Card, PageHeader } from '../shared'

function formatCountdown(totalSeconds: number): string {
  const clamped = Math.max(0, Math.floor(totalSeconds))
  const mins = Math.floor(clamped / 60)
  const secs = clamped % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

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
    progressionState,
    progressionError,
    openMokiStudioWithWave,
    startFocus,
    completeFocus,
    abandonFocus,
    spinWheel,
    claimDailyTargetReward,
    claimWeeklyChallengeReward,
    submitReferralCode,
  } = useMoki()

  const [durationMinutes, setDurationMinutes] = useState(25)
  const [selectedTaskId, setSelectedTaskId] = useState('')
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [focusBusy, setFocusBusy] = useState(false)
  const [spinBusy, setSpinBusy] = useState(false)
  const [spinResult, setSpinResult] = useState<SpinPrizeResponse | null>(null)
  const [dailyNotice, setDailyNotice] = useState<string | null>(null)
  const [copiedRef, setCopiedRef] = useState(false)
  const [friendRefInput, setFriendRefInput] = useState('')
  const [refNotice, setRefNotice] = useState<string | null>(null)

  const prog = progressionState?.progression
  const activeSession = progressionState?.active_session ?? null
  const recentSessions = progressionState?.recent_sessions ?? []
  const todayProg = progressionState?.today_progress
  const referrals = progressionState?.referrals ?? []
  const catalog = progressionState?.catalog ?? []

  useEffect(() => {
    if (!activeSession) return
    setNowMs(Date.now())
    const id = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [activeSession])

  const activePendingTasks = tasks.filter((t) => !t.done)
  const metrics = computeActivityOverview(tasks, notifications, weeklyPlan, new Date())
  const approvalNotifs = notifications.filter((n) => !n.read && n.type === 'approval_required')
  const totalPriority =
    metrics.priorityCounts.high + metrics.priorityCounts.medium + metrics.priorityCounts.low
  const maxTrend = Math.max(1, ...metrics.completionTrend7d.map((b) => b.count))

  const hasAttention =
    metrics.overdueTasks.length > 0 ||
    metrics.approachingTasks.length > 0 ||
    metrics.pendingApprovalsCount > 0

  let remainingSeconds = 0
  let focusProgressPct = 0
  let readyToComplete = false
  if (activeSession) {
    const startedMs = new Date(activeSession.started_at).getTime()
    const totalTargetSec = activeSession.target_minutes * 60
    const elapsedSec = Math.max(0, Math.floor((nowMs - startedMs) / 1000))
    remainingSeconds = Math.max(0, totalTargetSec - elapsedSec)
    focusProgressPct = Math.min(100, Math.round((elapsedSec / Math.max(1, totalTargetSec)) * 100))
    readyToComplete = elapsedSec >= Math.max(60, Math.floor(totalTargetSec * 0.8))
  }

  const inviteUrl =
    typeof window !== 'undefined' && prog?.referral_code
      ? `${window.location.origin}/login?ref=${prog.referral_code}`
      : prog?.referral_code ?? ''

  const handleStartFocus = async () => {
    setFocusBusy(true)
    const linked = activePendingTasks.find((t) => t.id === selectedTaskId) ?? null
    await startFocus({
      target_minutes: durationMinutes,
      task_id: linked?.id ?? null,
      task_title: linked?.title ?? null,
    })
    setFocusBusy(false)
  }

  const handleSpin = async () => {
    setSpinBusy(true)
    const res = await spinWheel()
    if (res) setSpinResult(res)
    setSpinBusy(false)
  }

  const handleClaimDaily = async () => {
    const reward = await claimDailyTargetReward()
    if (reward !== null) {
      setDailyNotice(`Claimed +${reward} Moki Coins!`)
    }
  }

  const handleCopyInvite = async () => {
    if (!inviteUrl || typeof navigator === 'undefined') return
    try {
      await navigator.clipboard.writeText(inviteUrl)
      setCopiedRef(true)
      window.setTimeout(() => setCopiedRef(false), 2000)
    } catch {
      // Clipboard blocked in non-HTTPS contexts
    }
  }

  const handleApplyFriendCode = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!friendRefInput.trim()) return
    const ok = await submitReferralCode(friendRefInput.trim())
    if (ok) {
      setRefNotice('Referral code linked! Complete onboarding or a focus/task session to claim +50 Moki Coins.')
      setFriendRefInput('')
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Focus Arena & Activity"
        title="Stay locked in. Earn Moki Coins."
        description="Complete focus sessions and daily targets to build streaks, unlock themes & wardrobe items, and awaken Sage."
        action={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={openMokiStudioWithWave}
              className="inline-flex items-center gap-2 rounded-full border border-border bg-white px-4 py-2.5 text-sm font-semibold text-plum shadow-soft transition-transform hover:-translate-y-0.5"
            >
              <Coins className="size-4 text-amber-600" aria-hidden="true" />
              {prog?.moki_coins ?? 0} Coins · Customize Moki
            </button>
            <button
              type="button"
              onClick={() => setView('chat')}
              className="inline-flex items-center gap-2 rounded-full bg-plum px-5 py-2.5 text-sm font-medium text-ivory transition-transform hover:scale-[1.01]"
            >
              Ask Moki
              <ArrowRight className="size-4" aria-hidden="true" />
            </button>
          </div>
        }
      />

      {progressionError && (
        <div role="alert" className="rounded-3xl border border-rose-200 bg-rose-50 px-5 py-3 text-xs text-rose-900">
          {progressionError}
        </div>
      )}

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

      {/* Focus Arena Top Grid */}
      <div className="grid gap-6 lg:grid-cols-[1.25fr_1fr]">
        {/* Focus Session Timer */}
        <Card className="border-lavender bg-white p-6">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-lavender/70 px-3 py-1 font-rounded text-xs font-semibold text-plum">
              <Timer className="size-3.5" aria-hidden="true" />
              Deep Focus Session
            </span>
            <span className="font-rounded text-xs text-plum-soft">
              {prog?.completed_sessions_count ?? 0} sessions · {prog?.total_focus_minutes ?? 0} min total
            </span>
          </div>

          {activeSession ? (
            <div className="mt-5 rounded-3xl bg-ivory p-6 text-center">
              {activeSession.task_title && (
                <p className="font-rounded text-xs font-medium text-plum-soft">
                  Focusing on: <span className="text-plum">{activeSession.task_title}</span>
                </p>
              )}
              <p className="mt-2 font-serif text-5xl tabular-nums text-plum sm:text-6xl">
                {formatCountdown(remainingSeconds)}
              </p>
              <div className="mx-auto mt-4 h-2 max-w-sm overflow-hidden rounded-full bg-lavender/60">
                <div
                  className="h-full rounded-full bg-plum transition-all duration-500"
                  style={{ width: `${Math.max(4, focusProgressPct)}%` }}
                />
              </div>
              <p className="mt-2 text-xs text-plum-soft">
                {readyToComplete
                  ? 'Goal window reached — claim your XP & Moki Coins!'
                  : `Stay focused for ${activeSession.target_minutes}m to earn coins & streak credit.`}
              </p>

              <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
                <button
                  type="button"
                  disabled={focusBusy}
                  onClick={async () => {
                    setFocusBusy(true)
                    await completeFocus(activeSession.id)
                    setFocusBusy(false)
                  }}
                  className={cn(
                    'inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold transition-all',
                    readyToComplete
                      ? 'bg-plum text-ivory shadow-soft'
                      : 'border border-border bg-white text-plum-soft hover:text-plum',
                  )}
                >
                  <Check className="size-4" aria-hidden="true" />
                  Complete &amp; Claim Coins
                </button>
                <button
                  type="button"
                  disabled={focusBusy}
                  onClick={async () => {
                    setFocusBusy(true)
                    await abandonFocus(activeSession.id)
                    setFocusBusy(false)
                  }}
                  className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-4 py-2.5 text-xs font-medium text-plum-soft hover:text-plum"
                >
                  <Square className="size-3.5" aria-hidden="true" />
                  End early (no reward)
                </button>
              </div>
            </div>
          ) : (
            <div className="mt-5 space-y-4">
              <div className="flex flex-wrap gap-2">
                {[25, 45, 60].map((mins) => (
                  <button
                    key={mins}
                    type="button"
                    onClick={() => setDurationMinutes(mins)}
                    className={cn(
                      'rounded-2xl border px-4 py-2.5 font-rounded text-sm font-semibold transition-all',
                      durationMinutes === mins
                        ? 'border-plum bg-plum text-ivory'
                        : 'border-border bg-ivory/70 text-plum hover:bg-white',
                    )}
                  >
                    {mins} min · +{Math.max(10, Math.round(mins * 0.6))} Coins
                  </button>
                ))}
              </div>

              <div>
                <label className="block font-rounded text-xs uppercase tracking-wider text-plum-soft">
                  Link to an active task (optional)
                </label>
                <select
                  value={selectedTaskId}
                  onChange={(e) => setSelectedTaskId(e.target.value)}
                  className="mt-1.5 w-full rounded-2xl border border-border bg-ivory/60 px-3.5 py-2.5 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                >
                  <option value="">General deep focus block</option>
                  {activePendingTasks.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title} ({t.priority})
                    </option>
                  ))}
                </select>
              </div>

              <button
                type="button"
                disabled={focusBusy}
                onClick={() => void handleStartFocus()}
                className="inline-flex items-center gap-2 rounded-full bg-plum px-6 py-3 text-sm font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5 disabled:opacity-50"
              >
                <Play className="size-4" aria-hidden="true" />
                {focusBusy ? 'Starting…' : `Start ${durationMinutes}m Focus Session`}
              </button>
            </div>
          )}

          {recentSessions.length > 0 && (
            <div className="mt-5 border-t border-border/70 pt-4">
              <p className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                Recent focus log
              </p>
              <ul className="mt-2 space-y-1.5">
                {recentSessions.slice(0, 3).map((s) => (
                  <li
                    key={s.id}
                    className="flex items-center justify-between gap-2 rounded-xl bg-ivory/80 px-3 py-2 text-xs"
                  >
                    <span className="truncate font-medium text-plum">
                      {s.task_title || `${s.target_minutes}m Focus Block`}
                    </span>
                    <span className="shrink-0 font-rounded text-plum-soft">
                      {s.status === 'completed' ? `+${s.coins_awarded} Coins` : s.status}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        {/* Streaks, Daily Targets, Coin Spin */}
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-3">
            <Card className="p-4 text-center">
              <Flame className="mx-auto size-5 text-orange-600" aria-hidden="true" />
              <p className="mt-1.5 font-serif text-2xl text-plum">{prog?.current_streak ?? 0}d</p>
              <p className="font-rounded text-[11px] text-plum-soft">Daily streak</p>
            </Card>
            <Card className="p-4 text-center">
              <Coins className="mx-auto size-5 text-amber-600" aria-hidden="true" />
              <p className="mt-1.5 font-serif text-2xl text-plum">{prog?.moki_coins ?? 0}</p>
              <p className="font-rounded text-[11px] text-plum-soft">Moki Coins</p>
            </Card>
            <Card className="p-4 text-center">
              <Trophy className="mx-auto size-5 text-violet-700" aria-hidden="true" />
              <p className="mt-1.5 font-serif text-2xl text-plum">{prog?.xp ?? 0}</p>
              <p className="font-rounded text-[11px] text-plum-soft">Total XP</p>
            </Card>
          </div>

          {/* Daily Targets */}
          <Card className="p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-serif text-lg text-plum">Daily Anti-Distraction Target</h2>
              {prog && prog.streak_shields > 0 && (
                <span className="inline-flex items-center gap-1 rounded-full bg-mint px-2.5 py-0.5 font-rounded text-xs font-medium text-plum">
                  <Shield className="size-3" aria-hidden="true" />
                  {prog.streak_shields} shield
                </span>
              )}
            </div>
            <div className="mt-3 space-y-2 text-xs text-plum">
              <div className="flex justify-between rounded-xl bg-ivory px-3 py-2">
                <span>Complete tasks today (+5 Coins each)</span>
                <span className="font-rounded font-semibold">
                  {todayProg?.tasks_completed_today ?? 0} / {todayProg?.target_tasks ?? 2}
                </span>
              </div>
              <div className="flex justify-between rounded-xl bg-ivory px-3 py-2">
                <span>Finish focus sessions</span>
                <span className="font-rounded font-semibold">
                  {todayProg?.sessions_completed_today ?? 0} / {todayProg?.target_sessions ?? 1}
                </span>
              </div>
            </div>
            {dailyNotice && (
              <p className="mt-2.5 text-xs font-semibold text-emerald-800">{dailyNotice}</p>
            )}
            <button
              type="button"
              disabled={!todayProg?.eligible_to_claim}
              onClick={() => void handleClaimDaily()}
              className="mt-3.5 w-full rounded-full bg-plum py-2.5 text-xs font-semibold text-ivory transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {todayProg?.claimed_today
                ? 'Daily target claimed today ✓'
                : 'Claim Daily Target Bonus (+35 Coins)'}
            </button>
          </Card>

          {/* Milestone Coin Spin */}
          <Card className="border-butter bg-butter/35 p-5">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="font-serif text-lg text-plum">Milestone Coin Spin</h2>
                <p className="text-xs text-plum-soft">
                  Earn 1 spin ticket every 3 completed focus sessions or 3-day streak milestone.
                </p>
              </div>
              <span className="shrink-0 rounded-full bg-white px-3 py-1 font-rounded text-xs font-bold text-plum">
                {prog?.spin_tickets ?? 0} tickets
              </span>
            </div>
            {spinResult && (
              <p className="mt-3 rounded-2xl bg-white px-3.5 py-2 text-xs font-semibold text-plum animate-pop-in">
                🎉 Spin result: {spinResult.label}
              </p>
            )}
            <button
              type="button"
              disabled={spinBusy || (prog?.spin_tickets ?? 0) < 1}
              onClick={() => void handleSpin()}
              className="mt-3.5 inline-flex w-full items-center justify-center gap-2 rounded-full bg-plum py-2.5 text-xs font-semibold text-ivory disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Sparkles className="size-3.5" aria-hidden="true" />
              {spinBusy ? 'Spinning…' : 'Spin Coin Wheel'}
            </button>
          </Card>
        </div>
      </div>

      {/* Refer a Friend */}
      <Card className="border-mint/70 bg-white p-6">
        <div className="grid gap-5 md:grid-cols-[1.2fr_1fr] md:items-center">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-mint px-3 py-1 font-rounded text-xs font-semibold text-plum">
              <Gift className="size-3.5" aria-hidden="true" />
              Refer a Friend · Free Random Theme
            </span>
            <h2 className="mt-2 font-serif text-xl text-plum">
              Invite a friend, unlock a random mystery theme free.
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-plum-soft">
              When your friend signs up with your link and completes onboarding or their first task/focus session, you
              unlock <strong>1 random unowned theme</strong> (like Diwali Glow or Winter Frost) + <strong>25 Coins</strong>,
              and your friend gets <strong>+50 starter Moki Coins</strong>.
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <code className="rounded-xl border border-border bg-ivory px-3 py-1.5 text-xs font-semibold text-plum">
                {prog?.referral_code ?? 'MOKI-LOADING'}
              </code>
              <button
                type="button"
                onClick={() => void handleCopyInvite()}
                className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-1.5 text-xs font-semibold text-ivory"
              >
                <Copy className="size-3.5" aria-hidden="true" />
                {copiedRef ? 'Invite link copied!' : 'Copy invite link'}
              </button>
              {referrals.length > 0 && (
                <span className="font-rounded text-xs text-plum-soft">
                  {referrals.filter((r) => r.status === 'claimed').length} activated invite(s)
                  {referrals[0]?.reward_theme_id &&
                    ` · Latest: ${catalog.find((c) => c.id === referrals[0].reward_theme_id)?.name ?? referrals[0].reward_theme_id}`}
                </span>
              )}
            </div>
          </div>

          <div className="rounded-2xl bg-ivory p-4">
            {prog?.referred_by_code ? (
              <p className="text-xs text-plum">
                Applied friend code <strong>{prog.referred_by_code}</strong>{' '}
                {prog.referral_activated
                  ? '— +50 welcome coins activated!'
                  : '— finish onboarding or a task/focus block to activate +50 Coins.'}
              </p>
            ) : (
              <form onSubmit={(e) => void handleApplyFriendCode(e)} className="space-y-2">
                <label className="block font-rounded text-xs font-medium text-plum">
                  Have a friend&apos;s referral code?
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={friendRefInput}
                    onChange={(e) => setFriendRefInput(e.target.value)}
                    placeholder="MOKI-XXXXXX"
                    className="w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs uppercase text-plum focus:outline-none"
                  />
                  <button
                    type="submit"
                    className="shrink-0 rounded-xl bg-plum px-3.5 py-1.5 text-xs font-semibold text-ivory"
                  >
                    Apply
                  </button>
                </div>
                {refNotice && <p className="text-[11px] text-emerald-800">{refNotice}</p>}
              </form>
            )}
          </div>
        </div>
      </Card>

      {/* Workspace Pulse KPI Strip */}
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

      {/* Analytics + Attention + Live Crew Log */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-6">
          <h2 className="font-serif text-xl text-plum">Workload &amp; 7-day completions</h2>
          <p className="mt-1 text-xs text-plum-soft">
            {metrics.insightText}
          </p>

          <div className="mt-4 space-y-2.5">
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
                  <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-ivory">
                    <div
                      className={cn('h-full rounded-full transition-all duration-300', row.tone)}
                      style={{ width: `${row.count > 0 ? Math.max(6, pct) : 0}%` }}
                    />
                  </div>
                </div>
              )
            })}
          </div>

          <div className="mt-5 grid grid-cols-7 items-end gap-2 rounded-2xl bg-ivory/80 p-4">
            {metrics.completionTrend7d.map((bucket) => {
              const heightPct =
                bucket.count > 0 ? Math.max(18, Math.round((bucket.count / maxTrend) * 100)) : 6
              return (
                <div key={bucket.isoDate} className="flex flex-col items-center gap-1.5">
                  <span className="font-rounded text-[11px] font-medium text-plum-soft">
                    {bucket.count}
                  </span>
                  <div className="flex h-16 w-full items-end justify-center">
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
                ? 'Reflects recorded task completion timestamps (`completed_at`).'
                : 'No timestamped completions recorded in the last 7 days yet.'}
            </span>
          </p>
        </Card>

        <Card className="p-6">
          <h2 className="font-serif text-xl text-plum">Attention &amp; crew log</h2>
          <p className="mt-1 text-xs text-plum-soft">
            Pending schedule approvals, overdue deadlines, and recent specialist actions.
          </p>

          {hasAttention && (
            <div className="mt-4 space-y-2.5">
              {weeklyPlan && !weeklyPlan.applied && (
                <div className="flex items-center justify-between gap-3 rounded-2xl border border-butter bg-butter/40 p-3">
                  <p className="text-xs font-semibold text-plum">
                    Sunny weekly plan awaiting approval ({weeklyPlan.plan.scheduled_tasks.length} blocks)
                  </p>
                  <button
                    type="button"
                    onClick={() => setView('schedule')}
                    className="shrink-0 rounded-full bg-plum px-3 py-1 text-xs font-medium text-ivory"
                  >
                    Review
                  </button>
                </div>
              )}
              {approvalNotifs.slice(0, 2).map((n) => (
                <div key={n.id} className="rounded-2xl border border-lavender bg-lavender/25 p-3 text-xs">
                  <p className="font-semibold text-plum">{n.title}</p>
                  <p className="text-plum-soft">{n.message}</p>
                </div>
              ))}
              {metrics.overdueTasks.slice(0, 3).map((t) => (
                <div
                  key={t.id}
                  className="flex items-center justify-between gap-2 rounded-2xl border border-peach bg-peach/25 p-3 text-xs"
                >
                  <span className="truncate font-semibold text-plum">Overdue: {t.title}</span>
                  <button
                    type="button"
                    onClick={() => setView('tasks')}
                    className="rounded-full bg-white px-2.5 py-0.5 font-medium text-plum"
                  >
                    Open
                  </button>
                </div>
              ))}
              {metrics.approachingTasks
                .filter((t) => !metrics.overdueTasks.some((o) => o.id === t.id))
                .slice(0, 2)
                .map((t) => (
                  <div
                    key={t.id}
                    className="flex items-center gap-2 rounded-2xl border border-border bg-ivory/70 p-3 text-xs"
                  >
                    <Clock className="size-3.5 text-plum-soft" aria-hidden="true" />
                    <span className="truncate font-medium text-plum">{t.title}</span>
                    <span className="ml-auto shrink-0 font-rounded text-plum-soft">{t.due}</span>
                  </div>
                ))}
            </div>
          )}

          {activities.length === 0 ? (
            <div className="mt-4 flex items-center justify-between gap-3 rounded-2xl bg-ivory p-4 text-xs text-plum-soft">
              <span className="inline-flex items-center gap-2">
                <Activity className="size-4" aria-hidden="true" />
                No crew actions logged yet.
              </span>
              <button
                type="button"
                onClick={() => setView('chat')}
                className="rounded-full bg-plum px-3 py-1 font-semibold text-ivory"
              >
                Ask Moki
              </button>
            </div>
          ) : (
            <ol className="relative mt-4">
              {activities.slice(0, 6).map((item, i, arr) => {
                const agent = agentById(item.agent)
                return (
                  <li key={item.id} className="relative flex gap-3 pb-4 last:pb-0">
                    {i < arr.length - 1 && (
                      <span
                        aria-hidden="true"
                        className="absolute left-5 top-10 h-[calc(100%-2.4rem)] w-px bg-border"
                      />
                    )}
                    <AgentAvatar id={item.agent} />
                    <div className="min-w-0 flex-1 pt-0.5">
                      <p className="text-xs text-plum">
                        <span className="font-semibold">{agent.nickname}</span>{' '}
                        {item.text.charAt(0).toLowerCase() + item.text.slice(1)}
                      </p>
                      <p className="mt-0.5 font-rounded text-[11px] text-plum-soft">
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

      {/* Weekly Challenge, Milestones & Reward Ledger */}
      {(progressionState?.weekly_challenge ||
        (progressionState?.milestones?.length ?? 0) > 0 ||
        (progressionState?.reward_history?.length ?? 0) > 0) && (
        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          {progressionState?.weekly_challenge && (
            <Card className="p-5">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-serif text-lg text-plum">Weekly Challenge</h2>
                <span className="rounded-full bg-lavender/60 px-2.5 py-0.5 font-rounded text-[11px] font-medium text-plum">
                  {progressionState.weekly_challenge.week_key}
                </span>
              </div>
              <p className="mt-1.5 text-xs text-plum-soft">
                Complete {progressionState.weekly_challenge.target_sessions} focus sprints or{' '}
                {progressionState.weekly_challenge.target_minutes} focus min this week to earn +
                {progressionState.weekly_challenge.coins_reward} Coins &amp; +
                {progressionState.weekly_challenge.xp_reward} XP.
              </p>
              <div className="mt-3 space-y-1.5 text-xs text-plum">
                <p>
                  Sessions:{' '}
                  <strong>
                    {progressionState.weekly_challenge.sessions_completed}/
                    {progressionState.weekly_challenge.target_sessions}
                  </strong>
                </p>
                <p>
                  Minutes:{' '}
                  <strong>
                    {progressionState.weekly_challenge.minutes_focused}/
                    {progressionState.weekly_challenge.target_minutes} min
                  </strong>
                </p>
              </div>
              <button
                type="button"
                disabled={
                  progressionState.weekly_challenge.claimed_this_week ||
                  !progressionState.weekly_challenge.eligible_to_claim
                }
                onClick={() => void claimWeeklyChallengeReward()}
                className="mt-4 w-full rounded-full bg-plum py-2 text-xs font-semibold text-ivory disabled:opacity-45"
              >
                {progressionState.weekly_challenge.claimed_this_week
                  ? 'Weekly Challenge Claimed'
                  : progressionState.weekly_challenge.eligible_to_claim
                    ? `Claim +${progressionState.weekly_challenge.coins_reward} Coins`
                    : 'Keep Focusing'}
              </button>
            </Card>
          )}

          {progressionState?.milestones && progressionState.milestones.length > 0 && (
            <Card className="p-5">
              <h2 className="font-serif text-lg text-plum">Milestones</h2>
              <ul className="mt-3 space-y-2">
                {progressionState.milestones.map((m) => (
                  <li
                    key={m.id}
                    className="flex items-center justify-between gap-2 rounded-xl bg-ivory px-3 py-2 text-xs text-plum"
                  >
                    <span className={cn(m.unlocked && 'font-semibold')}>
                      {m.unlocked ? '✓ ' : ''}
                      {m.title}
                    </span>
                    <span className="font-rounded text-[11px] text-plum-soft">
                      {m.progress}/{m.target}
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card className="p-5">
            <h2 className="font-serif text-lg text-plum">Reward Ledger</h2>
            <p className="mt-1 text-xs text-plum-soft">
              Authoritative backend audit of Coins, XP, and Shield changes.
            </p>
            {progressionState?.reward_history && progressionState.reward_history.length > 0 ? (
              <ul className="mt-3 max-h-44 space-y-1.5 overflow-y-auto pr-1">
                {progressionState.reward_history.slice(0, 8).map((item) => (
                  <li
                    key={item.id}
                    className="flex items-center justify-between gap-2 rounded-xl bg-ivory px-3 py-2 text-xs text-plum"
                  >
                    <span className="truncate">{item.description}</span>
                    <span className="shrink-0 font-rounded font-semibold">
                      {item.coins_delta !== 0
                        ? `${item.coins_delta > 0 ? '+' : ''}${item.coins_delta}c`
                        : ''}
                      {item.xp_delta ? ` +${item.xp_delta}xp` : ''}
                      {item.shields_delta ? ` +${item.shields_delta}🛡️` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-4 rounded-xl bg-ivory p-3 text-xs text-plum-soft">
                Complete a focus sprint, task, or spin to populate your ledger.
              </p>
            )}
          </Card>
        </div>
      )}
    </div>
  )
}
