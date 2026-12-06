'use client'

import Link from 'next/link'
import { useState } from 'react'
import {
  Brain,
  CalendarDays,
  Coins,
  Flame,
  LayoutGrid,
  ListTodo,
  LogIn,
  LogOut,
  Menu,
  MessageCircle,
  SlidersHorizontal,
  Users,
  X,
  type LucideIcon,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { isLocalDevAuthEnabled } from '@/lib/auth'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo, MokiMark } from '@/components/moki-logo'
import { computeYourDaySummary } from '@/workflow/analytics'
import { MokiProvider, useMoki, type View } from './moki-store'
import { MokiStudioModal } from './moki-studio-modal'
import { NotificationBell } from './notification-bell'
import { OnboardingFlow } from './onboarding-flow'
import { ProfilePreferencesModal } from './profile-preferences-modal'
import { OverviewView } from './views/overview-view'
import { ChatView } from './views/chat-view'
import { TasksView } from './views/tasks-view'
import { ScheduleView } from './views/schedule-view'
import { AgentsView } from './views/agents-view'
import { MemoryView } from './views/memory-view'
import { ActivityView } from './views/activity-view'

const nav: { id: View; label: string; icon: LucideIcon; tone: string }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutGrid, tone: 'bg-lavender' },
  { id: 'chat', label: 'Ask Moki', icon: MessageCircle, tone: 'bg-butter' },
  { id: 'tasks', label: 'My Tasks', icon: ListTodo, tone: 'bg-mint' },
  { id: 'schedule', label: 'My Schedule', icon: CalendarDays, tone: 'bg-peach' },
  { id: 'agents', label: 'My Agents', icon: Users, tone: 'bg-blush' },
  { id: 'memory', label: 'Memory', icon: Brain, tone: 'bg-lavender' },
  { id: 'activity', label: 'Focus Arena', icon: Flame, tone: 'bg-butter' },
]

function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const { view, setView, tasks } = useMoki()
  const pending = tasks.filter((t) => !t.done).length

  return (
    <ul className="flex flex-col gap-1">
      {nav.map(({ id, label, icon: Icon, tone }) => {
        const active = view === id
        return (
          <li key={id}>
            <button
              type="button"
              onClick={() => {
                setView(id)
                onNavigate?.()
              }}
              aria-current={active ? 'page' : undefined}
              className={cn(
                'group flex w-full items-center gap-3 rounded-2xl px-3 py-2.5 text-left text-[15px] font-medium transition-all duration-200',
                active ? 'bg-white text-plum shadow-soft' : 'text-plum-soft hover:bg-white/60 hover:text-plum',
              )}
            >
              <span
                className={cn(
                  'flex size-8 items-center justify-center rounded-xl transition-transform duration-200 group-hover:scale-105',
                  active ? tone : 'bg-plum/5',
                )}
              >
                <Icon className="size-4" aria-hidden="true" />
              </span>
              <span className="flex-1">{label}</span>
              {id === 'tasks' && pending > 0 && (
                <span className="rounded-full bg-plum px-2 py-0.5 font-rounded text-xs text-ivory">{pending}</span>
              )}
            </button>
          </li>
        )
      })}
    </ul>
  )
}

function SidebarFooter({ onNavigate }: { onNavigate?: () => void }) {
  const {
    authUser,
    signOut,
    workspaceUser,
    workspaceError,
    workspaceLoading,
    tasks,
    profile,
    setView,
    setProfileModalOpen,
  } = useMoki()
  const displayName = profile?.display_name || authUser?.name || workspaceUser
  const displaySub = profile?.primary_focus
    ? `${profile.primary_focus.charAt(0).toUpperCase() + profile.primary_focus.slice(1)} focus`
    : authUser?.email || 'Moki Workspace'
  const initial = (displayName.trim()[0] || 'M').toUpperCase()
  const summary = computeYourDaySummary(tasks, new Date(), workspaceError, workspaceLoading)

  return (
    <div className="mt-auto space-y-4">
      <div className="rounded-3xl bg-plum p-4 text-ivory">
        <div className="flex items-center justify-between gap-2">
          <p className="font-rounded text-xs uppercase tracking-widest text-butter">Your Day</p>
          {summary.state === 'ready' && (
            <span className="rounded-full bg-white/10 px-2 py-0.5 font-rounded text-[11px] font-semibold text-butter">
              {summary.progressPercent}%
            </span>
          )}
        </div>

        {summary.state === 'loading' && (
          <p className="mt-2.5 text-sm text-ivory/80">Loading today&apos;s tasks...</p>
        )}

        {summary.state === 'unavailable' && (
          <p className="mt-2.5 text-sm text-ivory/80">
            Workspace metrics unavailable. Reconnect to view live progress.
          </p>
        )}

        {summary.state === 'empty' && (
          <p className="mt-2.5 text-sm text-ivory/80">
            No tasks scheduled yet. Add one in My Tasks or Ask Moki.
          </p>
        )}

        {summary.state === 'ready' && (
          <div className="mt-2.5 space-y-2.5">
            <div className="flex items-baseline justify-between text-xs text-ivory/85">
              <span>{summary.remainingToday} remaining</span>
              <span>{summary.completedToday} done today</span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/15">
              <div
                className="h-full rounded-full bg-mint transition-all duration-300"
                style={{ width: `${summary.progressPercent}%` }}
              />
            </div>
            {summary.nextDeadlineTitle && (
              <p className="truncate text-xs text-ivory/75" title={summary.nextDeadlineTitle}>
                Next: <span className="font-medium text-ivory">{summary.nextDeadlineTitle}</span>
                {summary.nextDeadlineDue ? ` (${summary.nextDeadlineDue})` : ''}
              </p>
            )}
          </div>
        )}

        <button
          type="button"
          onClick={() => {
            setView('activity')
            onNavigate?.()
          }}
          className="mt-3 inline-flex items-center gap-1.5 font-rounded text-xs font-medium text-butter transition-opacity hover:opacity-85"
        >
          Open Focus Arena
          <Flame className="size-3.5" aria-hidden="true" />
        </button>
      </div>

      <div className="flex items-center justify-between gap-2 px-1">
        <button
          type="button"
          onClick={() => {
            setProfileModalOpen(true)
            onNavigate?.()
          }}
          title="Edit profile & agent preferences"
          className="flex min-w-0 flex-1 items-center gap-3 rounded-2xl p-1 text-left transition-colors hover:bg-white/70"
        >
          {authUser?.avatar ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={authUser.avatar}
              alt={displayName}
              className="size-10 shrink-0 rounded-full object-cover ring-2 ring-white"
            />
          ) : (
            <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-peach font-serif text-lg text-plum">
              {initial}
            </span>
          )}
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-plum">{displayName}</p>
            <p className="truncate font-rounded text-xs text-plum-soft">{displaySub}</p>
          </div>
        </button>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => {
              setProfileModalOpen(true)
              onNavigate?.()
            }}
            title="Profile & crew preferences"
            aria-label="Profile and crew preferences"
            className="inline-flex size-8 items-center justify-center rounded-full text-plum-soft transition-colors hover:bg-white hover:text-plum"
          >
            <SlidersHorizontal className="size-4" />
          </button>

          {authUser ? (
            <button
              type="button"
              onClick={() => void signOut()}
              title="Sign out"
              aria-label="Sign out"
              className="inline-flex size-8 items-center justify-center rounded-full text-plum-soft transition-colors hover:bg-white hover:text-plum"
            >
              <LogOut className="size-4" />
            </button>
          ) : (
            <Link
              href="/login"
              title="Sign in"
              aria-label="Sign in"
              className="inline-flex size-8 items-center justify-center rounded-full text-plum-soft transition-colors hover:bg-white hover:text-plum"
            >
              <LogIn className="size-4" />
            </Link>
          )}
        </div>
      </div>
    </div>
  )
}

function CurrentView() {
  const { view } = useMoki()
  return (
    <div key={view} className="animate-pop-in">
      {view === 'overview' && <OverviewView />}
      {view === 'chat' && <ChatView />}
      {view === 'tasks' && <TasksView />}
      {view === 'schedule' && <ScheduleView />}
      {view === 'agents' && <AgentsView />}
      {view === 'memory' && <MemoryView />}
      {view === 'activity' && <ActivityView />}
    </div>
  )
}

function Shell() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { openMokiStudioWithWave, progressionState, authUser, authLoading } = useMoki()
  const coins = progressionState?.progression?.moki_coins ?? 0
  const streak = progressionState?.progression?.current_streak ?? 0

  if (!authLoading && !authUser && !isLocalDevAuthEnabled()) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center bg-ivory px-4 py-12">
        <div className="w-full max-w-md rounded-[2rem] border border-border bg-white p-8 text-center shadow-lift">
          <div className="flex justify-center">
            <MokiLogo />
          </div>
          <div className="mt-5 flex justify-center">
            <MokiCompanion expression="waving" size="md" label="Moki waving welcome" />
          </div>
          <h1 className="mt-4 font-serif text-3xl text-plum">Sign in to open your workspace</h1>
          <p className="mt-2 text-sm text-plum-soft">
            Your tasks, schedules, Moki Coins, and AI crew are scoped privately to your account.
          </p>
          <div className="mt-6 flex flex-col gap-2.5">
            <Link
              href="/login"
              className="inline-flex items-center justify-center rounded-full bg-plum px-6 py-3 text-sm font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5"
            >
              Sign in with Google or Email
            </Link>
            <Link
              href="/status"
              className="inline-flex items-center justify-center rounded-full border border-border bg-ivory px-5 py-2.5 text-sm font-medium text-plum hover:bg-muted"
            >
              System Status &amp; Troubleshoot
            </Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-dvh overflow-x-clip bg-ivory lg:flex">
      <aside className="sticky top-0 hidden h-dvh w-72 shrink-0 flex-col gap-8 border-r border-sidebar-border bg-sidebar p-5 lg:flex">
        <div className="flex items-center gap-2.5 px-2 pt-1">
          <button
            type="button"
            onClick={openMokiStudioWithWave}
            title="Customize your Moki"
            aria-label="Open Customize Your Moki"
            className="rounded-xl transition-transform hover:scale-105 focus-visible:outline-2 focus-visible:outline-plum"
          >
            <MokiMark />
          </button>
          <Link href="/" aria-label="Back to Moki home" className="font-serif text-2xl font-semibold tracking-tight text-plum">
            moki<span className="text-[#e0704f]">.</span>
          </Link>
        </div>
        <nav aria-label="Dashboard">
          <NavList />
        </nav>
        <SidebarFooter />
      </aside>

      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-border bg-ivory/85 px-4 py-3 backdrop-blur-md lg:hidden">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={openMokiStudioWithWave}
            title="Customize your Moki"
            aria-label="Open Customize Your Moki"
            className="rounded-xl transition-transform hover:scale-105"
          >
            <MokiMark />
          </button>
          <Link href="/" aria-label="Back to Moki home" className="font-serif text-2xl font-semibold tracking-tight text-plum">
            moki<span className="text-[#e0704f]">.</span>
          </Link>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={openMokiStudioWithWave}
            aria-label="Moki coins and studio"
            className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-3 py-1.5 font-rounded text-xs font-semibold text-plum shadow-xs"
          >
            <Coins className="size-3.5 text-amber-600" aria-hidden="true" />
            {coins}
          </button>
          <NotificationBell align="right" />
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="inline-flex size-10 items-center justify-center rounded-full border border-border bg-white"
            aria-label="Open navigation"
            aria-expanded={mobileOpen}
            aria-controls="mobile-dashboard-nav"
          >
            <Menu className="size-5" />
          </button>
        </div>
      </header>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button
            type="button"
            className="absolute inset-0 animate-in fade-in bg-plum/30"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
          />
          <div
            id="mobile-dashboard-nav"
            className="absolute inset-y-0 left-0 flex w-[82%] max-w-xs animate-in slide-in-from-left flex-col gap-6 bg-sidebar p-5 shadow-lift"
          >
            <div className="flex items-center justify-between">
              <MokiLogo />
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="inline-flex size-9 items-center justify-center rounded-full bg-white"
                aria-label="Close navigation"
              >
                <X className="size-4" />
              </button>
            </div>
            <nav aria-label="Dashboard mobile">
              <NavList onNavigate={() => setMobileOpen(false)} />
            </nav>
            <SidebarFooter onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="hidden items-center justify-end gap-3 px-6 pt-5 lg:flex lg:px-10">
          <button
            type="button"
            onClick={openMokiStudioWithWave}
            aria-label="Open Customize Your Moki studio"
            className="inline-flex items-center gap-2 rounded-full border border-border bg-white px-3.5 py-1.5 font-rounded text-xs font-semibold text-plum shadow-soft transition-transform hover:-translate-y-0.5"
          >
            <Coins className="size-3.5 text-amber-600" aria-hidden="true" />
            <span>{coins} Coins</span>
            {streak > 0 && <span className="text-plum-soft">· {streak}d</span>}
          </button>
          <NotificationBell align="right" />
        </div>
        <main className="min-w-0 flex-1 px-4 pb-16 pt-6 sm:px-6 lg:px-10 lg:pt-4">
          <div className="mx-auto max-w-6xl">
            <OnboardingFlow />
            <CurrentView />
          </div>
        </main>
      </div>
      <ProfilePreferencesModal />
      <MokiStudioModal />
    </div>
  )
}

export function AppShell() {
  return (
    <MokiProvider>
      <Shell />
    </MokiProvider>
  )
}
