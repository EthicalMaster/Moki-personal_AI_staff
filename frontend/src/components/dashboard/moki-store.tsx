'use client'

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { initializeAuthSession, isLocalDevAuthEnabled, signOutAuth, subscribeAuth, type AuthUser } from '@/lib/auth'
import { toFriendlyErrorMessage } from '@/lib/friendly-errors'
import { buildMokiCosmetics } from '@/components/moki-cosmetics'
import type { MokiCustomisationSlots } from '@/components/moki-companion'
import type { ActivityItem, AgentId, Memory, Priority, Routine, Task } from '@/lib/moki-data'
import {
  abandonFocusSession,
  applyReferralCode,
  approveProposal,
  approveSunnyWeeklyPlan,
  cancelRun,
  claimDailyTarget,
  claimWeeklyChallenge,
  completeFocusSession,
  connectOrgEmail,
  createRun,
  createSunnyWeeklyPlan,
  createWorkspaceMemory,
  createWorkspaceRoutine,
  createWorkspaceTask,
  deleteNotification,
  deleteWorkspaceMemory,
  deleteWorkspaceRoutine,
  deleteWorkspaceTask,
  disconnectOrgEmail,
  equipCosmetics,
  executeAgent,
  fetchNotifications,
  fetchOnboardingState,
  fetchProfile,
  fetchProgressionState,
  fetchRecentRuns,
  fetchWorkspaceState,
  markAllNotificationsRead,
  markNotificationRead,
  onboardingBack,
  onboardingRestart,
  onboardingResume,
  onboardingSkip,
  proposeOrgEmailSchedule,
  replyToRun,
  spinCoinWheel,
  startFocusSession,
  streamRunEvents,
  submitOnboardingAnswer,
  syncGmailNotices,
  unlockCatalogItem,
  unlockSageAgent,
  updateProfile,
  updateWorkspaceMemory,
  updateWorkspaceTask,
  uploadKnowledgeMaterial,
  warmUpBackend,
  WorkflowApiError,
  WorkflowConfigError,
  type GmailNoticeSyncResponse,
} from '@/workflow/client'
import { HELP_TEXT, parseSlashCommand } from '@/workflow/commands'
import { deriveExecutionTimeline, mapSpecialistToRoleId } from '@/workflow/timeline'
import type {
  AgentSource,
  ApprovalDecision,
  BackendActivity,
  BackendMemory,
  BackendTask,
  MemoryCategory,
  NotificationItem,
  OnboardingStepResponse,
  ProgressionStateResponse,
  RunEvent,
  RunStatus,
  RunSummaryRecord,
  SpinPrizeResponse,
  SunnyWeeklyPlanResponse,
  UpdateProfileRequest,
  UserProfileRecord,
} from '@/workflow/types'

export type View = 'overview' | 'chat' | 'tasks' | 'schedule' | 'agents' | 'memory' | 'activity'

export type ChatMessage = {
  id: string
  role: 'user' | 'moki'
  text: string
  bullets?: string[]
  sources?: AgentSource[]
  agents?: AgentId[]
  runId?: string
  runStatus?: RunStatus
  events?: RunEvent[]
  error?: string
  incompleteWarnings?: string[]
  passedReview?: boolean
  isSyntheticPreview?: boolean
  approvalDecision?: ApprovalDecision
  approvalSubmitting?: boolean
  sunnyProposalId?: string
}

type MokiState = {
  view: View
  setView: (v: View) => void
  authUser: AuthUser | null
  authLoading: boolean
  signOut: () => Promise<void>
  workspaceUser: string
  workspaceLoading: boolean
  workspaceError: string | null
  refreshWorkspace: () => Promise<void>
  tasks: Task[]
  routines: Routine[]
  memories: Memory[]
  activities: ActivityItem[]
  weeklyPlan: SunnyWeeklyPlanResponse | null
  weeklyPlanLoading: boolean
  toggleTask: (id: string) => void
  addTask: (input: {
    title: string
    priority: Priority
    due: string
    agent: AgentId
    durationMinutes?: number
    deadline?: string | null
    start?: string | null
    end?: string | null
  }) => Promise<void>
  editTask: (
    id: string,
    patch: {
      title?: string
      priority?: Priority
      durationMinutes?: number | null
      deadline?: string | null
      start?: string | null
      end?: string | null
      note?: string | null
      status?: 'pending' | 'completed'
      allowOverlap?: boolean
    },
  ) => Promise<void>
  removeTask: (id: string) => void
  addRoutine: (input: { title: string; days: string[]; start_time: string; end_time: string }) => Promise<void>
  removeRoutine: (id: string) => void
  addMemory: (
    category: MemoryCategory,
    text: string,
    opts?: {
      bucket?: 'profile' | 'knowledge' | 'experience' | 'conversation'
      title?: string | null
      confidence?: 'confirmed' | 'inferred'
      agentAccess?: Array<'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'>
    },
  ) => Promise<void>
  editMemory: (
    id: string,
    patch: {
      category?: MemoryCategory
      bucket?: 'profile' | 'knowledge' | 'experience' | 'conversation'
      title?: string | null
      text?: string
      confidence?: 'confirmed' | 'inferred'
      agentAccess?: Array<'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'>
    },
  ) => Promise<void>
  uploadKnowledgeDoc: (input: {
    title: string
    content: string
    sourceLabel?: string | null
    agentAccess?: Array<'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'>
  }) => Promise<void>
  removeMemory: (id: string) => void
  generateWeeklyPlan: (startDate?: string, opts?: { horizonDays?: number; rolling?: boolean }) => Promise<void>
  clearWeeklyPlan: () => void
  resolveWeeklyPlan: (proposalId: string, decision: ApprovalDecision) => Promise<void>
  connectOrgMail: (email: string) => Promise<boolean>
  disconnectOrgMail: () => Promise<void>
  proposeFromOrgEmail: (payload: {
    messages?: Array<{ sender: string; subject: string; body: string }>
    ics_or_notice_text?: string
    start_date?: string
  }) => Promise<SunnyWeeklyPlanResponse | null>
  syncGmailSchedule: () => Promise<GmailNoticeSyncResponse | null>
  notifications: NotificationItem[]
  unreadCount: number
  notificationsLoading: boolean
  notificationsError: string | null
  refreshNotifications: () => Promise<void>
  markNotificationAsRead: (id: string) => Promise<void>
  markAllNotificationsAsRead: () => Promise<void>
  removeNotification: (id: string) => Promise<void>
  messages: ChatMessage[]
  thinking: AgentId[] | null
  sendMessage: (text: string) => void
  cancelActiveRun: (runId: string) => Promise<void>
  submitApproval: (messageId: string, decision: ApprovalDecision) => void
  clearChat: () => void
  chatHistoryLoading: boolean
  loadChatHistory: () => Promise<void>
  profile: UserProfileRecord | null
  profileLoading: boolean
  profileError: string | null
  onboardingStep: OnboardingStepResponse | null
  onboardingLoading: boolean
  onboardingSubmitting: boolean
  onboardingError: string | null
  onboardingDismissedBanner: boolean
  dismissOnboardingBanner: () => void
  profileModalOpen: boolean
  setProfileModalOpen: (open: boolean) => void
  refreshProfile: () => Promise<void>
  saveProfileUpdates: (payload: UpdateProfileRequest) => Promise<UserProfileRecord | null>
  answerOnboarding: (answer: unknown, questionId?: string | null) => Promise<OnboardingStepResponse | null>
  goBackOnboarding: () => Promise<void>
  skipOnboarding: (skipAll?: boolean) => Promise<void>
  restartOnboarding: () => Promise<void>
  resumeOnboarding: () => Promise<void>
  progressionState: ProgressionStateResponse | null
  progressionLoading: boolean
  progressionError: string | null
  mokiStudioOpen: boolean
  setMokiStudioOpen: (open: boolean) => void
  openMokiStudioWithWave: () => void
  previewTheme: string | null
  setPreviewTheme: (theme: string | null) => void
  mokiCosmetics: MokiCustomisationSlots
  refreshProgression: () => Promise<void>
  startFocus: (payload: { target_minutes: number; task_id?: string | null; task_title?: string | null }) => Promise<void>
  completeFocus: (sessionId: string) => Promise<void>
  abandonFocus: (sessionId: string) => Promise<void>
  spinWheel: () => Promise<SpinPrizeResponse | null>
  claimDailyTargetReward: () => Promise<number | null>
  claimWeeklyChallengeReward: () => Promise<number | null>
  buyCatalogItem: (itemId: string) => Promise<boolean>
  equipMokiItems: (payload: {
    active_theme?: string
    equipped_hat?: string | null
    equipped_outfit?: string | null
    equipped_accessory?: string | null
  }) => Promise<boolean>
  unlockSage: () => Promise<boolean>
  submitReferralCode: (code: string) => Promise<boolean>
}

const MokiContext = createContext<MokiState | null>(null)

export function getProposalIdFromEvents(events?: RunEvent[]): string | null {
  if (!events || events.length === 0) return null
  for (let i = events.length - 1; i >= 0; i -= 1) {
    const evt = events[i]
    if (evt.type === 'proposal_ready') {
      const raw = evt.data.proposal_id
      if (typeof raw === 'string' && raw.trim()) {
        return raw.trim()
      }
      return null
    }
  }
  return null
}

function formatWorkflowError(err: unknown): string {
  if (err instanceof WorkflowConfigError) {
    return toFriendlyErrorMessage(err.message)
  }
  if (err instanceof WorkflowApiError) {
    return toFriendlyErrorMessage(err.message)
  }
  if (err instanceof TypeError && /fetch/i.test(err.message)) {
    return 'Still connecting to the Moki server — it may be waking up (~30–50s after inactivity). Wait a moment and try again.'
  }
  if (err instanceof Error && err.message) {
    return toFriendlyErrorMessage(err.message)
  }
  return 'Something didn’t go as planned while talking to Moki. Please try again.'
}

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException
    ? err.name === 'AbortError'
    : err instanceof Error && err.name === 'AbortError'
}

function mapPriority(raw?: string): Priority {
  if (raw === 'high' || raw === 'P0') return 'high'
  if (raw === 'medium' || raw === 'P1') return 'medium'
  return 'low'
}

function formatRelativeTime(iso: string): string {
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return 'Just now'
  const diffSec = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000))
  if (diffSec < 60) return 'Just now'
  const diffMin = Math.floor(diffSec / 60)
  if (diffMin < 60) return `${diffMin} min ago`
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) return `${diffHr} hr${diffHr === 1 ? '' : 's'} ago`
  return dt.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

function mapBackendTask(t: BackendTask): Task {
  const start = t.start ? new Date(t.start) : null
  const end = t.end ? new Date(t.end) : null
  const hasWindow =
    start !== null &&
    end !== null &&
    !Number.isNaN(start.getTime()) &&
    !Number.isNaN(end.getTime())

  const note =
    t.note ||
    (hasWindow
      ? `${start.toLocaleDateString('en-IN', {
          day: 'numeric',
          month: 'short',
        })} · ${start.toLocaleTimeString('en-IN', {
          hour: 'numeric',
          minute: '2-digit',
        })} – ${end.toLocaleTimeString('en-IN', {
          hour: 'numeric',
          minute: '2-digit',
        })}`
      : t.duration_minutes
        ? `${t.duration_minutes} min · Flexible`
        : undefined)

  const due = hasWindow
    ? start.toLocaleString('en-IN', {
        day: 'numeric',
        month: 'short',
        hour: 'numeric',
        minute: '2-digit',
      })
    : t.due_label
      ? t.due_label
      : t.deadline
        ? new Date(t.deadline).toLocaleString('en-IN', {
            day: 'numeric',
            month: 'short',
            hour: 'numeric',
            minute: '2-digit',
          })
        : 'Flexible'

  return {
    id: t.id,
    title: t.title,
    note,
    priority: mapPriority(t.priority),
    due,
    agent: t.agent ?? (t.task_type === 'fixed' ? 'task' : 'planner'),
    done: t.status === 'completed',
    start: t.start ?? null,
    end: t.end ?? null,
    durationMinutes: t.duration_minutes ?? null,
    deadline: t.deadline ?? null,
    completedAt: t.completed_at ?? null,
    taskType: t.task_type ?? (hasWindow ? 'fixed' : 'flexible'),
    manualEdited: Boolean(t.manual_edited),
    needsReviewReason: t.needs_review_reason ?? null,
  }
}

function mapBackendMemory(m: BackendMemory): Memory {
  return {
    id: m.id,
    category: m.category,
    bucket: m.memory_category ?? 'profile',
    title: m.title ?? null,
    text: m.text,
    sourceType: m.source_type ?? 'user_explicit',
    sourceLabel: m.source_label ?? null,
    confidence: m.confidence ?? 'confirmed',
    agentAccess: m.agent_access ?? ['moki', 'scout', 'sunny', 'pip', 'echo', 'sage'],
    learned: formatRelativeTime(m.created_at),
  }
}

function mapBackendActivity(a: BackendActivity): ActivityItem {
  return {
    id: a.id,
    agent: a.agent,
    text: a.text,
    time: formatRelativeTime(a.created_at),
    createdAt: a.created_at,
  }
}

function formatSunnyPlanText(response: SunnyWeeklyPlanResponse): { text: string; bullets: string[] } {
  const { plan } = response
  const scheduled = plan.scheduled_tasks ?? []
  const unscheduled = plan.unscheduled_tasks ?? []

  const bullets: string[] = scheduled.map((task) => {
    const start = new Date(task.start)
    const end = new Date(task.end)
    const timeRange =
      !Number.isNaN(start.getTime()) && !Number.isNaN(end.getTime())
        ? `${start.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })} · ${start.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })} – ${end.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}`
        : task.date ?? 'Scheduled'
    return `${task.title}${task.priority ? ` (${task.priority})` : ''} — ${timeRange}`
  })

  for (const item of unscheduled) {
    bullets.push(`Unscheduled: ${item.title} — ${item.reason}`)
  }

  const summary =
    response.nothing_to_schedule && response.polite_message
      ? response.polite_message
      : scheduled.length > 0
        ? `Sunny prepared a weekly plan (${plan.week_start} to ${plan.week_end}) with ${scheduled.length} scheduled task(s). Review and approve below to apply it.`
        : `Sunny checked your schedule (${plan.week_start} to ${plan.week_end}) — no unscheduled deadlines needed a calendar block right now.`

  return { text: summary, bullets }
}

function normalizeSources(raw: unknown): AgentSource[] | undefined {
  if (!Array.isArray(raw)) return undefined
  const out: AgentSource[] = []
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue
    const rec = item as Record<string, unknown>
    if (typeof rec.url === 'string' && rec.url.trim()) {
      out.push({
        title: typeof rec.title === 'string' && rec.title.trim() ? rec.title.trim() : rec.url.trim(),
        url: rec.url.trim(),
        content: typeof rec.content === 'string' ? rec.content : '',
      })
    }
  }
  return out.length > 0 ? out : undefined
}

export function applyEventToMessage(message: ChatMessage, event: RunEvent): ChatMessage {
  const existingEvents = message.events ?? []
  const alreadyPresent = existingEvents.some((item) => item.seq === event.seq)
  const nextEvents = alreadyPresent
    ? existingEvents
    : [...existingEvents, event].sort((a, b) => a.seq - b.seq)

  const isSyntheticPreview =
    Boolean(message.isSyntheticPreview) ||
    event.data.synthetic === true ||
    event.data.label === 'synthetic-stub'

  let nextStatus: RunStatus = message.runStatus ?? 'running'
  let nextText = message.text
  let nextError = message.error
  let nextSources = message.sources
  let nextAgents = message.agents
  let nextWarnings = message.incompleteWarnings
  let nextPassedReview = message.passedReview

  switch (event.type) {
    case 'request_understood': {
      if (nextStatus === 'queued') nextStatus = 'running'
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      }
      break
    }
    case 'execution_plan_created': {
      if (nextStatus === 'queued') nextStatus = 'running'
      if (Array.isArray(event.data.required_agents)) {
        const mapped = event.data.required_agents
          .map((a) => (typeof a === 'string' ? mapSpecialistToRoleId(a) : null))
          .filter((a): a is AgentId => a !== null)
        nextAgents = mapped.length > 0 ? mapped : undefined
      }
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      }
      break
    }
    case 'delegation_started':
    case 'specialist_started':
    case 'review_started':
    case 'revision_requested': {
      if (nextStatus === 'queued') nextStatus = 'running'
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      }
      break
    }
    case 'specialist_completed':
    case 'review_passed':
    case 'specialist_failed':
    case 'notification_created': {
      if (nextStatus === 'queued') nextStatus = 'running'
      break
    }
    case 'final_response_ready': {
      nextStatus = 'completed'
      const body =
        typeof event.data.answer === 'string' && event.data.answer.trim()
          ? event.data.answer.trim()
          : typeof event.data.summary === 'string' && event.data.summary.trim()
            ? event.data.summary.trim()
            : nextText
      nextText = body
      nextSources = normalizeSources(event.data.sources) ?? nextSources
      if (Array.isArray(event.data.incomplete_warnings)) {
        nextWarnings = event.data.incomplete_warnings.filter(
          (w): w is string => typeof w === 'string' && w.trim().length > 0,
        )
      }
      if (typeof event.data.passed_review === 'boolean') {
        nextPassedReview = event.data.passed_review
      }
      if (Array.isArray(event.data.required_agents)) {
        const mapped = event.data.required_agents
          .map((a) => (typeof a === 'string' ? mapSpecialistToRoleId(a) : null))
          .filter((a): a is AgentId => a !== null)
        nextAgents = mapped.length > 0 ? mapped : undefined
      }
      break
    }
    case 'change_understood': {
      if (nextStatus === 'queued') nextStatus = 'running'
      nextAgents = nextAgents ?? ['task']
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      } else if (!nextText || nextText === 'Starting workflow run…') {
        nextText = 'Understood your scheduling request.'
      }
      break
    }
    case 'conflict_found': {
      if (nextStatus === 'queued') nextStatus = 'running'
      if (!nextText || nextText === 'Starting workflow run…') {
        nextText = 'Identified a conflict in the schedule.'
      }
      break
    }
    case 'proposal_ready': {
      nextStatus = 'awaiting_approval'
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      } else if (!nextText || nextText === 'Starting workflow run…') {
        nextText = 'Prepared a schedule proposal awaiting your approval.'
      }
      nextSources = normalizeSources(event.data.sources) ?? nextSources
      if (Array.isArray(event.data.incomplete_warnings)) {
        nextWarnings = event.data.incomplete_warnings.filter(
          (w): w is string => typeof w === 'string' && w.trim().length > 0,
        )
      }
      break
    }
    case 'plan_saved': {
      nextStatus = 'completed'
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      } else if (typeof event.data.message === 'string' && event.data.message.trim()) {
        nextText = event.data.message.trim()
      }
      break
    }
    case 'needs_clarification': {
      nextStatus = 'running'
      if (typeof event.data.question === 'string' && event.data.question.trim()) {
        nextText = event.data.question.trim()
      } else {
        nextText = 'I need a little more information before proceeding.'
      }
      break
    }
    case 'run_cancelled': {
      nextStatus = 'cancelled'
      nextText =
        typeof event.data.summary === 'string' && event.data.summary.trim()
          ? event.data.summary.trim()
          : 'Stopped the run at your request.'
      break
    }
    case 'run_failed': {
      nextStatus = 'failed'
      nextError = toFriendlyErrorMessage(
        typeof event.data.reason === 'string' && event.data.reason.trim()
          ? event.data.reason.trim()
          : null,
        'Moki couldn’t finish this step. Please try phrasing it again.',
      )
      break
    }
  }

  return {
    ...message,
    agents: nextAgents,
    runStatus: nextStatus,
    events: nextEvents,
    text: nextText,
    sources: nextSources,
    incompleteWarnings: nextWarnings,
    passedReview: nextPassedReview,
    error: nextError,
    isSyntheticPreview,
  }
}

export function hydrateRunsToMessages(runs: RunSummaryRecord[]): {
  messages: ChatMessage[]
  pendingClarification: { runId: string; mokiMsgId: string; lastEventId: number } | null
} {
  const chronological = [...runs].reverse()
  const hydrated: ChatMessage[] = []
  let pendingClarification: { runId: string; mokiMsgId: string; lastEventId: number } | null = null

  for (const run of chronological) {
    hydrated.push({
      id: `hist-user-${run.run_id}`,
      role: 'user',
      text: run.message,
    })

    const mokiMsgId = `hist-moki-${run.run_id}`
    let msg: ChatMessage = {
      id: mokiMsgId,
      role: 'moki',
      text: run.status === 'queued' ? 'Understanding your request…' : '',
      runId: run.run_id,
      runStatus: run.status,
      approvalDecision: run.approval_decision ?? undefined,
      events: [],
    }

    const sortedEvents = [...(run.events ?? [])].sort((a, b) => a.seq - b.seq)
    for (const evt of sortedEvents) {
      msg = applyEventToMessage(msg, evt)
    }

    msg = {
      ...msg,
      runStatus: run.status,
      approvalDecision: run.approval_decision ?? msg.approvalDecision,
    }

    const lastEvt = sortedEvents[sortedEvents.length - 1]
    if (run.status === 'awaiting_approval' && lastEvt?.type === 'needs_clarification') {
      pendingClarification = {
        runId: run.run_id,
        mokiMsgId,
        lastEventId: lastEvt.seq,
      }
    }

    hydrated.push(msg)
  }

  return { messages: hydrated, pendingClarification }
}

export function MokiProvider({ children }: { children: React.ReactNode }) {
  const [view, setViewState] = useState<View>('overview')
  const [authUser, setAuthUser] = useState<AuthUser | null>(null)
  const [authLoading, setAuthLoading] = useState<boolean>(true)
  const [workspaceUser, setWorkspaceUser] = useState<string>('Workspace')
  const [workspaceLoading, setWorkspaceLoading] = useState<boolean>(true)
  const [workspaceError, setWorkspaceError] = useState<string | null>(null)
  const [tasks, setTasks] = useState<Task[]>([])
  const [routines, setRoutines] = useState<Routine[]>([])
  const [memories, setMemories] = useState<Memory[]>([])
  const [activities, setActivities] = useState<ActivityItem[]>([])
  const [weeklyPlan, setWeeklyPlan] = useState<SunnyWeeklyPlanResponse | null>(null)
  const [weeklyPlanLoading, setWeeklyPlanLoading] = useState<boolean>(false)
  const [progressionState, setProgressionState] = useState<ProgressionStateResponse | null>(null)
  const [progressionLoading, setProgressionLoading] = useState<boolean>(true)
  const [progressionError, setProgressionError] = useState<string | null>(null)
  const [mokiStudioOpen, setMokiStudioOpen] = useState<boolean>(false)
  const [previewTheme, setPreviewTheme] = useState<string | null>(null)
  const [notifications, setNotifications] = useState<NotificationItem[]>([])
  const [unreadCount, setUnreadCount] = useState<number>(0)
  const [notificationsLoading, setNotificationsLoading] = useState<boolean>(true)
  const [notificationsError, setNotificationsError] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [thinking, setThinking] = useState<AgentId[] | null>(null)
  const [chatHistoryLoading, setChatHistoryLoading] = useState<boolean>(false)
  const [profile, setProfile] = useState<UserProfileRecord | null>(null)
  const [profileLoading, setProfileLoading] = useState<boolean>(true)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [onboardingStep, setOnboardingStep] = useState<OnboardingStepResponse | null>(null)
  const [onboardingLoading, setOnboardingLoading] = useState<boolean>(true)
  const [onboardingSubmitting, setOnboardingSubmitting] = useState<boolean>(false)
  const [onboardingError, setOnboardingError] = useState<string | null>(null)
  const [onboardingDismissedBanner, setOnboardingDismissedBanner] = useState<boolean>(false)
  const [profileModalOpen, setProfileModalOpen] = useState<boolean>(false)

  const idRef = useRef(0)
  const messagesRef = useRef<ChatMessage[]>([])
  messagesRef.current = messages

  const activeStreamRef = useRef<AbortController | null>(null)
  const lastSyncedAuthKeyRef = useRef<string | null>(null)
  const pendingClarificationRef = useRef<{
    runId: string
    mokiMsgId: string
    lastEventId: number
  } | null>(null)
  const inFlightRef = useRef(false)
  const approvingIdsRef = useRef<Set<string>>(new Set())

  const nextId = () => `id-${++idRef.current}`

  const refreshNotifications = useCallback(async () => {
    try {
      const data = await fetchNotifications({ limit: 50 })
      setNotifications(data.notifications)
      setUnreadCount(data.unread_count)
      setNotificationsError(null)
    } catch (err) {
      setNotificationsError(formatWorkflowError(err))
    } finally {
      setNotificationsLoading(false)
    }
  }, [])

  const refreshWorkspace = useCallback(async () => {
    try {
      const state = await fetchWorkspaceState()
      setWorkspaceUser(state.user_id)
      setTasks(state.tasks.map(mapBackendTask))
      setRoutines(state.routines)
      setMemories(state.memories.map(mapBackendMemory))
      setActivities(state.activities.map(mapBackendActivity))
      setWorkspaceError(null)
    } catch (err) {
      setWorkspaceError(formatWorkflowError(err))
    } finally {
      setWorkspaceLoading(false)
    }
  }, [])

  const refreshProfile = useCallback(async () => {
    try {
      const [profileData, stepData] = await Promise.all([
        fetchProfile(),
        fetchOnboardingState(),
      ])
      setProfile(profileData)
      setOnboardingStep(stepData)
      setProfileError(null)
      setOnboardingError(null)
    } catch (err) {
      const msg = formatWorkflowError(err)
      setProfileError(msg)
      setOnboardingError(msg)
    } finally {
      setProfileLoading(false)
      setOnboardingLoading(false)
    }
  }, [])

  const dismissOnboardingBanner = useCallback(() => {
    setOnboardingDismissedBanner(true)
  }, [])

  const saveProfileUpdates = useCallback(
    async (payload: UpdateProfileRequest): Promise<UserProfileRecord | null> => {
      try {
        const updated = await updateProfile(payload)
        setProfile(updated)
        setProfileError(null)
        await refreshWorkspace()
        return updated
      } catch (err) {
        setProfileError(formatWorkflowError(err))
        return null
      }
    },
    [refreshWorkspace],
  )

  const answerOnboarding = useCallback(
    async (answer: unknown, questionId?: string | null): Promise<OnboardingStepResponse | null> => {
      setOnboardingSubmitting(true)
      setOnboardingError(null)
      try {
        const res = await submitOnboardingAnswer({
          question_id: questionId ?? onboardingStep?.current_question?.question_id ?? null,
          answer,
        })
        setOnboardingStep(res)
        setProfile(res.profile)
        setOnboardingDismissedBanner(false)
        await refreshWorkspace()
        return res
      } catch (err) {
        setOnboardingError(formatWorkflowError(err))
        return null
      } finally {
        setOnboardingSubmitting(false)
      }
    },
    [onboardingStep?.current_question?.question_id, refreshWorkspace],
  )

  const goBackOnboarding = useCallback(async () => {
    setOnboardingSubmitting(true)
    setOnboardingError(null)
    try {
      const res = await onboardingBack()
      setOnboardingStep(res)
      setProfile(res.profile)
    } catch (err) {
      setOnboardingError(formatWorkflowError(err))
    } finally {
      setOnboardingSubmitting(false)
    }
  }, [])

  const skipOnboarding = useCallback(async (skipAll = false) => {
    setOnboardingSubmitting(true)
    setOnboardingError(null)
    try {
      const res = await onboardingSkip(skipAll)
      setOnboardingStep(res)
      setProfile(res.profile)
      if (!skipAll) {
        await refreshWorkspace()
      }
    } catch (err) {
      setOnboardingError(formatWorkflowError(err))
    } finally {
      setOnboardingSubmitting(false)
    }
  }, [refreshWorkspace])

  const restartOnboarding = useCallback(async () => {
    setOnboardingSubmitting(true)
    setOnboardingError(null)
    try {
      const res = await onboardingRestart()
      setOnboardingStep(res)
      setProfile(res.profile)
      setOnboardingDismissedBanner(false)
      setProfileModalOpen(false)
    } catch (err) {
      setOnboardingError(formatWorkflowError(err))
    } finally {
      setOnboardingSubmitting(false)
    }
  }, [])

  const resumeOnboarding = useCallback(async () => {
    setOnboardingSubmitting(true)
    setOnboardingError(null)
    try {
      const res = await onboardingResume()
      setOnboardingStep(res)
      setProfile(res.profile)
      setOnboardingDismissedBanner(false)
    } catch (err) {
      setOnboardingError(formatWorkflowError(err))
    } finally {
      setOnboardingSubmitting(false)
    }
  }, [])

  const loadChatHistory = useCallback(async () => {
    setChatHistoryLoading(true)
    try {
      const data = await fetchRecentRuns({ limit: 12, includeEvents: true })
      const restored = hydrateRunsToMessages(data.runs ?? [])
      setMessages((prev) => (prev.length === 0 ? restored.messages : prev))
      if (restored.pendingClarification && !pendingClarificationRef.current) {
        pendingClarificationRef.current = restored.pendingClarification
      }
    } catch {
      // Non-fatal if backend history endpoint unavailable in local older process.
    } finally {
      setChatHistoryLoading(false)
    }
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const raw = new URLSearchParams(window.location.search).get('view')
    if (
      raw === 'overview' ||
      raw === 'chat' ||
      raw === 'tasks' ||
      raw === 'schedule' ||
      raw === 'agents' ||
      raw === 'memory' ||
      raw === 'activity'
    ) {
      setViewState(raw)
    }
  }, [])

  useEffect(() => {
    let active = true
    const unsub = subscribeAuth((user) => {
      if (!active) return
      setAuthUser(user)
    })
    void initializeAuthSession().then((user) => {
      if (!active) return
      void warmUpBackend()
      const authKey = user ? `${user.id}:${user.accessToken ? 'jwt' : 'dev'}` : 'anon'
      lastSyncedAuthKeyRef.current = authKey
      setAuthUser(user)
      setAuthLoading(false)
      if (!user && !isLocalDevAuthEnabled()) {
        setWorkspaceLoading(false)
        setNotificationsLoading(false)
        setProfileLoading(false)
        setOnboardingLoading(false)
        setProgressionLoading(false)
        return
      }
      void refreshWorkspace()
      void refreshNotifications()
      void refreshProfile()
      void loadChatHistory()
    })

    const onFocus = () => {
      if (document.visibilityState === 'visible' && (lastSyncedAuthKeyRef.current !== 'anon' || isLocalDevAuthEnabled())) {
        void refreshNotifications()
      }
    }
    window.addEventListener('focus', onFocus)
    const intervalId = window.setInterval(() => {
      if (document.visibilityState === 'visible' && (lastSyncedAuthKeyRef.current !== 'anon' || isLocalDevAuthEnabled())) {
        void refreshNotifications()
      }
    }, 60000)

    return () => {
      active = false
      unsub()
      window.removeEventListener('focus', onFocus)
      window.clearInterval(intervalId)
      activeStreamRef.current?.abort()
      activeStreamRef.current = null
      inFlightRef.current = false
    }
  }, [refreshWorkspace, refreshNotifications, refreshProfile, loadChatHistory])

  useEffect(() => {
    if (authLoading) return
    const authKey = authUser
      ? `${authUser.id}:${authUser.accessToken ? 'jwt' : 'dev'}`
      : 'anon'
    if (lastSyncedAuthKeyRef.current === authKey) return
    lastSyncedAuthKeyRef.current = authKey

    setMessages([])
    pendingClarificationRef.current = null
    if (!authUser && !isLocalDevAuthEnabled()) {
      setWorkspaceLoading(false)
      setNotificationsLoading(false)
      setProfileLoading(false)
      setOnboardingLoading(false)
      setProgressionLoading(false)
      return
    }
    void refreshWorkspace()
    void refreshNotifications()
    void refreshProfile()
    void loadChatHistory()
  }, [
    authLoading,
    authUser,
    refreshWorkspace,
    refreshNotifications,
    refreshProfile,
    loadChatHistory,
  ])

  const signOut = useCallback(async () => {
    await signOutAuth()
    setAuthUser(null)
    setProfile(null)
    setOnboardingStep(null)
    setMessages([])
    pendingClarificationRef.current = null
  }, [])

  const setView = useCallback((v: View) => {
    setViewState(v)
    if (typeof window !== 'undefined') window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [])

  const markNotificationAsRead = useCallback(async (id: string) => {
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, read: true } : n)),
    )
    setUnreadCount((c) => Math.max(0, c - 1))
    try {
      await markNotificationRead(id)
      await refreshNotifications()
    } catch (err) {
      setNotificationsError(formatWorkflowError(err))
      await refreshNotifications()
    }
  }, [refreshNotifications])

  const markAllNotificationsAsRead = useCallback(async () => {
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })))
    setUnreadCount(0)
    try {
      await markAllNotificationsRead()
      await refreshNotifications()
    } catch (err) {
      setNotificationsError(formatWorkflowError(err))
      await refreshNotifications()
    }
  }, [refreshNotifications])

  const removeNotification = useCallback(async (id: string) => {
    setNotifications((prev) => prev.filter((n) => n.id !== id))
    try {
      await deleteNotification(id)
      await refreshNotifications()
    } catch (err) {
      setNotificationsError(formatWorkflowError(err))
      await refreshNotifications()
    }
  }, [refreshNotifications])

  const refreshProgression = useCallback(async () => {
    try {
      const state = await fetchProgressionState()
      setProgressionState(state)
      setProgressionError(null)
    } catch (err) {
      setProgressionError(formatWorkflowError(err))
    } finally {
      setProgressionLoading(false)
    }
  }, [])

  const openMokiStudioWithWave = useCallback(() => {
    setMokiStudioOpen(true)
  }, [])

  useEffect(() => {
    if (!mokiStudioOpen) {
      setPreviewTheme(null)
    }
  }, [mokiStudioOpen])

  useEffect(() => {
    if (typeof document === 'undefined') return
    const theme = previewTheme || progressionState?.progression?.active_theme || 'classic'
    if (theme === 'classic') {
      document.documentElement.removeAttribute('data-moki-theme')
    } else {
      document.documentElement.setAttribute('data-moki-theme', theme)
    }
  }, [previewTheme, progressionState?.progression?.active_theme])

  useEffect(() => {
    if (!authLoading && (authUser || isLocalDevAuthEnabled())) {
      void refreshProgression()
    }
  }, [authLoading, authUser, refreshProgression])

  useEffect(() => {
    if (typeof window === 'undefined' || authLoading || !authUser) return
    const pendingRef = window.localStorage.getItem('moki_pending_referral_code')?.trim()
    if (!pendingRef) return
    window.localStorage.removeItem('moki_pending_referral_code')
    void applyReferralCode(pendingRef)
      .then(() => refreshProgression())
      .catch(() => {
        // Ignore invalid/already-applied referral codes silently on auto-apply.
      })
  }, [authLoading, authUser, refreshProgression])

  const startFocus = useCallback(
    async (payload: { target_minutes: number; task_id?: string | null; task_title?: string | null }) => {
      try {
        await startFocusSession(payload)
        setProgressionError(null)
        await refreshProgression()
      } catch (err) {
        setProgressionError(formatWorkflowError(err))
      }
    },
    [refreshProgression],
  )

  const completeFocus = useCallback(
    async (sessionId: string) => {
      try {
        await completeFocusSession(sessionId)
        setProgressionError(null)
        await Promise.all([refreshProgression(), refreshWorkspace(), refreshNotifications()])
      } catch (err) {
        setProgressionError(formatWorkflowError(err))
      }
    },
    [refreshProgression, refreshWorkspace, refreshNotifications],
  )

  const abandonFocus = useCallback(
    async (sessionId: string) => {
      try {
        await abandonFocusSession(sessionId)
        setProgressionError(null)
        await refreshProgression()
      } catch (err) {
        setProgressionError(formatWorkflowError(err))
      }
    },
    [refreshProgression],
  )

  const spinWheel = useCallback(async (): Promise<SpinPrizeResponse | null> => {
    try {
      const res = await spinCoinWheel()
      setProgressionError(null)
      await Promise.all([refreshProgression(), refreshNotifications()])
      return res
    } catch (err) {
      setProgressionError(formatWorkflowError(err))
      return null
    }
  }, [refreshProgression, refreshNotifications])

  const claimDailyTargetReward = useCallback(async (): Promise<number | null> => {
    try {
      const res = await claimDailyTarget()
      setProgressionError(null)
      await Promise.all([refreshProgression(), refreshNotifications()])
      return res.reward_coins
    } catch (err) {
      setProgressionError(formatWorkflowError(err))
      return null
    }
  }, [refreshProgression, refreshNotifications])

  const claimWeeklyChallengeReward = useCallback(async (): Promise<number | null> => {
    try {
      const res = await claimWeeklyChallenge()
      setProgressionError(null)
      await Promise.all([refreshProgression(), refreshNotifications()])
      return res.reward_coins
    } catch (err) {
      setProgressionError(formatWorkflowError(err))
      return null
    }
  }, [refreshProgression, refreshNotifications])

  const buyCatalogItem = useCallback(
    async (itemId: string): Promise<boolean> => {
      try {
        await unlockCatalogItem(itemId)
        setProgressionError(null)
        await Promise.all([refreshProgression(), refreshNotifications()])
        return true
      } catch (err) {
        setProgressionError(formatWorkflowError(err))
        return false
      }
    },
    [refreshProgression, refreshNotifications],
  )

  const equipMokiItems = useCallback(
    async (payload: {
      active_theme?: string
      equipped_hat?: string | null
      equipped_outfit?: string | null
      equipped_accessory?: string | null
    }): Promise<boolean> => {
      try {
        await equipCosmetics(payload)
        setProgressionError(null)
        await refreshProgression()
        return true
      } catch (err) {
        setProgressionError(formatWorkflowError(err))
        return false
      }
    },
    [refreshProgression],
  )

  const unlockSage = useCallback(async (): Promise<boolean> => {
    try {
      await unlockSageAgent()
      setProgressionError(null)
      await Promise.all([refreshProgression(), refreshNotifications()])
      return true
    } catch (err) {
      setProgressionError(formatWorkflowError(err))
      return false
    }
  }, [refreshProgression, refreshNotifications])

  const submitReferralCode = useCallback(
    async (code: string): Promise<boolean> => {
      try {
        await applyReferralCode(code)
        setProgressionError(null)
        await refreshProgression()
        return true
      } catch (err) {
        setProgressionError(formatWorkflowError(err))
        return false
      }
    },
    [refreshProgression],
  )

  const mokiCosmetics = useMemo(
    () =>
      buildMokiCosmetics({
        hat: progressionState?.progression?.equipped_hat,
        outfit: progressionState?.progression?.equipped_outfit,
        accessory: progressionState?.progression?.equipped_accessory,
      }),
    [
      progressionState?.progression?.equipped_hat,
      progressionState?.progression?.equipped_outfit,
      progressionState?.progression?.equipped_accessory,
    ],
  )

  const toggleTask = useCallback(
    (id: string) => {
      const existing = tasks.find((t) => t.id === id)
      if (!existing) return
      const nextStatus = existing.done ? 'pending' : 'completed'
      setTasks((prev) => prev.map((t) => (t.id === id ? { ...t, done: !t.done } : t)))
      void updateWorkspaceTask(id, { status: nextStatus })
        .then(() => Promise.all([refreshWorkspace(), refreshNotifications(), refreshProgression()]))
        .catch((err) => {
          setWorkspaceError(formatWorkflowError(err))
          void refreshWorkspace()
        })
    },
    [tasks, refreshWorkspace, refreshNotifications, refreshProgression],
  )

  const addTask: MokiState['addTask'] = useCallback(
    async (input) => {
      const created = await createWorkspaceTask({
        title: input.title,
        priority: input.priority,
        due_label: input.due,
        deadline: input.deadline ?? null,
        start: input.start ?? null,
        end: input.end ?? null,
        duration_minutes: input.durationMinutes ?? 60,
        agent: input.agent,
      })
      setTasks((prev) => [mapBackendTask(created), ...prev])
      await Promise.all([refreshWorkspace(), refreshNotifications()])
    },
    [refreshWorkspace, refreshNotifications],
  )

  const editTask: MokiState['editTask'] = useCallback(
    async (id, patch) => {
      const updated = await updateWorkspaceTask(id, {
        title: patch.title,
        priority: patch.priority,
        duration_minutes: patch.durationMinutes,
        deadline: patch.deadline,
        start: patch.start,
        end: patch.end,
        note: patch.note,
        status: patch.status,
        allow_overlap: patch.allowOverlap,
      })
      setTasks((prev) => prev.map((t) => (t.id === id ? mapBackendTask(updated) : t)))
      await refreshWorkspace()
    },
    [refreshWorkspace],
  )

  const removeTask = useCallback(
    (id: string) => {
      setTasks((prev) => prev.filter((t) => t.id !== id))
      void deleteWorkspaceTask(id)
        .then(() => refreshWorkspace())
        .catch((err) => {
          setWorkspaceError(formatWorkflowError(err))
          void refreshWorkspace()
        })
    },
    [refreshWorkspace],
  )

  const addRoutine: MokiState['addRoutine'] = useCallback(
    async (input) => {
      const created = await createWorkspaceRoutine(input)
      setRoutines((prev) => [...prev, created])
      await refreshWorkspace()
    },
    [refreshWorkspace],
  )

  const removeRoutine = useCallback(
    (id: string) => {
      setRoutines((prev) => prev.filter((r) => r.id !== id))
      void deleteWorkspaceRoutine(id)
        .then(() => refreshWorkspace())
        .catch((err) => {
          setWorkspaceError(formatWorkflowError(err))
          void refreshWorkspace()
        })
    },
    [refreshWorkspace],
  )

  const addMemory: MokiState['addMemory'] = useCallback(
    async (category, text, opts) => {
      const created = await createWorkspaceMemory({
        category,
        text,
        memory_category: opts?.bucket ?? 'profile',
        title: opts?.title ?? null,
        confidence: opts?.confidence ?? 'confirmed',
        agent_access: opts?.agentAccess ?? ['moki', 'scout', 'sunny', 'pip', 'echo', 'sage'],
      })
      setMemories((prev) => [mapBackendMemory(created), ...prev])
      await refreshWorkspace()
    },
    [refreshWorkspace],
  )

  const editMemory: MokiState['editMemory'] = useCallback(
    async (id, patch) => {
      const updated = await updateWorkspaceMemory(id, {
        category: patch.category,
        memory_category: patch.bucket,
        title: patch.title,
        text: patch.text,
        confidence: patch.confidence,
        agent_access: patch.agentAccess,
      })
      setMemories((prev) => prev.map((m) => (m.id === id ? mapBackendMemory(updated) : m)))
      await refreshWorkspace()
    },
    [refreshWorkspace],
  )

  const uploadKnowledgeDoc: MokiState['uploadKnowledgeDoc'] = useCallback(
    async (input) => {
      const created = await uploadKnowledgeMaterial({
        title: input.title,
        content: input.content,
        source_label: input.sourceLabel ?? input.title,
        agent_access: input.agentAccess ?? ['moki', 'sage', 'scout', 'echo'],
      })
      setMemories((prev) => [mapBackendMemory(created), ...prev])
      await refreshWorkspace()
    },
    [refreshWorkspace],
  )

  const removeMemory = useCallback(
    (id: string) => {
      setMemories((prev) => prev.filter((m) => m.id !== id))
      void deleteWorkspaceMemory(id)
        .then(() => refreshWorkspace())
        .catch((err) => {
          setWorkspaceError(formatWorkflowError(err))
          void refreshWorkspace()
        })
    },
    [refreshWorkspace],
  )

  const generateWeeklyPlan = useCallback(
    async (startDate?: string, opts?: { horizonDays?: number; rolling?: boolean }) => {
      setWeeklyPlanLoading(true)
      try {
        const res = await createSunnyWeeklyPlan(startDate, {
          horizon_days: opts?.horizonDays ?? 7,
          rolling: opts?.rolling ?? true,
          allow_polite_empty: true,
        })
        setWeeklyPlan(res)
        setWorkspaceError(null)
        await Promise.all([refreshWorkspace(), refreshNotifications()])
      } catch (err) {
        setWorkspaceError(formatWorkflowError(err))
      } finally {
        setWeeklyPlanLoading(false)
      }
    },
    [refreshWorkspace, refreshNotifications],
  )

  const clearWeeklyPlan = useCallback(() => {
    setWeeklyPlan(null)
  }, [])

  const resolveWeeklyPlan = useCallback(
    async (proposalId: string, decision: ApprovalDecision) => {
      setWeeklyPlanLoading(true)
      try {
        await approveSunnyWeeklyPlan(proposalId, decision)
        setWeeklyPlan(null)
        setWorkspaceError(null)
        await Promise.all([refreshWorkspace(), refreshNotifications()])
      } catch (err) {
        setWorkspaceError(formatWorkflowError(err))
      } finally {
        setWeeklyPlanLoading(false)
      }
    },
    [refreshWorkspace, refreshNotifications],
  )

  const connectOrgMail = useCallback(
    async (email: string): Promise<boolean> => {
      setWorkspaceError(null)
      try {
        const res = await connectOrgEmail(email)
        setProfile(res.profile)
        return true
      } catch (err) {
        setWorkspaceError(formatWorkflowError(err))
        return false
      }
    },
    [],
  )

  const disconnectOrgMail = useCallback(async () => {
    setWorkspaceError(null)
    try {
      const res = await disconnectOrgEmail()
      setProfile(res.profile)
    } catch (err) {
      setWorkspaceError(formatWorkflowError(err))
    }
  }, [])

  const proposeFromOrgEmail = useCallback(
    async (payload: {
      messages?: Array<{ sender: string; subject: string; body: string }>
      ics_or_notice_text?: string
      start_date?: string
    }): Promise<SunnyWeeklyPlanResponse | null> => {
      setWeeklyPlanLoading(true)
      setWorkspaceError(null)
      try {
        const res = await proposeOrgEmailSchedule(payload)
        setWeeklyPlan(res)
        await Promise.all([refreshWorkspace(), refreshNotifications()])
        return res
      } catch (err) {
        setWorkspaceError(formatWorkflowError(err))
        return null
      } finally {
        setWeeklyPlanLoading(false)
      }
    },
    [refreshWorkspace, refreshNotifications],
  )

  const syncGmailSchedule = useCallback(async (): Promise<GmailNoticeSyncResponse | null> => {
    setWeeklyPlanLoading(true)
    setWorkspaceError(null)
    try {
      const res = await syncGmailNotices()
      setWeeklyPlan(res.proposal)
      await Promise.all([refreshWorkspace(), refreshNotifications()])
      return res
    } catch (err) {
      setWorkspaceError(formatWorkflowError(err))
      return null
    } finally {
      setWeeklyPlanLoading(false)
    }
  }, [refreshWorkspace, refreshNotifications])

  const cancelActiveRun = useCallback(
    async (runId: string) => {
      try {
        await cancelRun(runId)
        activeStreamRef.current?.abort()
        activeStreamRef.current = null
        inFlightRef.current = false
        setThinking(null)
        setMessages((prev) =>
          prev.map((m) =>
            m.runId === runId && (m.runStatus === 'queued' || m.runStatus === 'running')
              ? { ...m, runStatus: 'cancelled', text: 'Stopped the run at your request.' }
              : m,
          ),
        )
        await refreshNotifications()
      } catch (err) {
        setWorkspaceError(formatWorkflowError(err))
      }
    },
    [refreshNotifications],
  )

  const clearChat = useCallback(() => {
    if (activeStreamRef.current) {
      activeStreamRef.current.abort()
      activeStreamRef.current = null
    }
    inFlightRef.current = false
    pendingClarificationRef.current = null
    approvingIdsRef.current.clear()
    setThinking(null)
    setMessages([])
  }, [])

  const sendMessage = useCallback(
    (text: string) => {
      const trimmed = text.trim()
      if (!trimmed || inFlightRef.current) return

      const parsed = parseSlashCommand(trimmed)

      const appendLocalReply = (reply: Omit<ChatMessage, 'id' | 'role'>) => {
        const userMsgId = nextId()
        const mokiMsgId = nextId()
        setMessages((prev) => [
          ...prev,
          { id: userMsgId, role: 'user', text: trimmed },
          { id: mokiMsgId, role: 'moki', ...reply },
        ])
      }

      if (parsed.kind === 'help') {
        appendLocalReply({ text: HELP_TEXT })
        return
      }

      if (parsed.kind === 'unknown') {
        appendLocalReply({
          text: `Unknown command "${parsed.command}".\n\n${HELP_TEXT}`,
          error: `Unsupported slash command: ${parsed.command}`,
        })
        return
      }

      if (parsed.kind === 'scout' && !parsed.query) {
        appendLocalReply({
          agents: ['research'],
          text: 'Please provide a question for Scout, e.g. `/scout latest AI agent frameworks`.',
        })
        return
      }

      if (parsed.kind === 'echo' && !parsed.instruction) {
        appendLocalReply({
          agents: ['communication'],
          text: 'Please provide a writing instruction for Echo, e.g. `/echo Write a polite follow-up email to my team`.',
        })
        return
      }

      if (parsed.kind === 'sage' && !parsed.query) {
        appendLocalReply({
          agents: ['research'],
          text: 'Please provide a topic for Sage, e.g. `/sage Explain dynamic programming with an active-recall quiz`.',
        })
        return
      }

      if (parsed.kind === 'pip' && !parsed.task) {
        appendLocalReply({
          agents: ['task'],
          text: 'Please provide a task for Pip, e.g. `/pip Schedule design review tomorrow at 3 PM for 1 hour`.',
        })
        return
      }

      if (parsed.kind === 'sunny' && parsed.invalidArg) {
        appendLocalReply({
          agents: ['planner'],
          text: `Invalid date "${parsed.invalidArg}" for /sunny. Use \`/sunny\` or \`/sunny YYYY-MM-DD\`.`,
          error: 'Invalid date format for /sunny.',
        })
        return
      }

      if (activeStreamRef.current) {
        activeStreamRef.current.abort()
        activeStreamRef.current = null
      }

      const controller = new AbortController()
      activeStreamRef.current = controller
      inFlightRef.current = true

      const updateMessageById = (id: string, updater: (msg: ChatMessage) => ChatMessage) => {
        setMessages((prev) => prev.map((m) => (m.id === id ? updater(m) : m)))
      }

      if (parsed.kind === 'scout' || parsed.kind === 'echo' || parsed.kind === 'sage' || parsed.kind === 'sunny') {
        pendingClarificationRef.current = null
        const userMsgId = nextId()
        const mokiMsgId = nextId()
        const agentList: AgentId[] =
          parsed.kind === 'scout' || parsed.kind === 'sage'
            ? ['research']
            : parsed.kind === 'echo'
              ? ['communication']
              : ['planner']
        const loadingText =
          parsed.kind === 'scout'
            ? 'Researching the web with Scout…'
            : parsed.kind === 'echo'
              ? 'Drafting with Echo…'
              : parsed.kind === 'sage'
                ? 'Preparing your study breakdown with Sage…'
                : 'Building your weekly plan with Sunny…'

        setMessages((prev) => [
          ...prev,
          { id: userMsgId, role: 'user', text: trimmed },
          {
            id: mokiMsgId,
            role: 'moki',
            text: loadingText,
            agents: agentList,
            runStatus: 'running',
          },
        ])
        setThinking(agentList)

        void (async () => {
          try {
            if (parsed.kind === 'scout') {
              const res = await executeAgent('scout', parsed.query, { signal: controller.signal })
              if (controller.signal.aborted) return
              updateMessageById(mokiMsgId, (m) => ({
                ...m,
                text: res.answer,
                sources: res.sources,
                runStatus: 'completed',
                error: undefined,
              }))
              await Promise.all([refreshWorkspace(), refreshNotifications()])
            } else if (parsed.kind === 'echo') {
              const res = await executeAgent('echo', parsed.instruction, { signal: controller.signal })
              if (controller.signal.aborted) return
              updateMessageById(mokiMsgId, (m) => ({
                ...m,
                text: res.answer,
                runStatus: 'completed',
                error: undefined,
              }))
              await Promise.all([refreshWorkspace(), refreshNotifications()])
            } else if (parsed.kind === 'sage') {
              const res = await executeAgent('sage', parsed.query, { signal: controller.signal })
              if (controller.signal.aborted) return
              updateMessageById(mokiMsgId, (m) => ({
                ...m,
                text: res.answer,
                runStatus: 'completed',
                error: undefined,
              }))
              await Promise.all([refreshWorkspace(), refreshNotifications()])
            } else {
              const res = await createSunnyWeeklyPlan(parsed.startDate, {
                signal: controller.signal,
                rolling: true,
                horizon_days: 7,
                allow_polite_empty: true,
              })
              if (controller.signal.aborted) return
              setWeeklyPlan(res)
              const formatted = formatSunnyPlanText(res)
              updateMessageById(mokiMsgId, (m) => ({
                ...m,
                text: formatted.text,
                bullets: formatted.bullets,
                sunnyProposalId: res.proposal_id ?? undefined,
                runStatus: res.requires_approval ? 'awaiting_approval' : 'completed',
                error: undefined,
              }))
              await Promise.all([refreshWorkspace(), refreshNotifications()])
            }
          } catch (err) {
            if (controller.signal.aborted || isAbortError(err)) {
              return
            }
            const errorMessage = formatWorkflowError(err)
            updateMessageById(mokiMsgId, (m) => ({
              ...m,
              text: '',
              runStatus: 'failed',
              error: errorMessage,
            }))
          } finally {
            if (activeStreamRef.current === controller) {
              activeStreamRef.current = null
              setThinking(null)
            }
            inFlightRef.current = false
          }
        })()
        return
      }

      // Natural conversation (Moki orchestration) or explicit /pip
      const isExplicitPip = parsed.kind === 'pip'
      if (isExplicitPip) {
        pendingClarificationRef.current = null
      }
      const workflowMessage = isExplicitPip
        ? `Schedule this task with Pip: ${parsed.task}`
        : parsed.message
      const pendingClarification = isExplicitPip ? null : pendingClarificationRef.current

      const userMsgId = nextId()
      const mokiMsgId = pendingClarification?.mokiMsgId ?? nextId()

      setMessages((prev) => {
        const nextMessages: ChatMessage[] = [
          ...prev,
          { id: userMsgId, role: 'user', text: trimmed },
        ]

        if (!pendingClarification) {
          nextMessages.push({
            id: mokiMsgId,
            role: 'moki',
            text: 'Understanding your request…',
            agents: isExplicitPip ? ['task'] : undefined,
            runStatus: 'queued',
            events: [],
          })
        }

        return nextMessages
      })
      // Do not mark specialists active until backend emits specialist_started.
      setThinking(isExplicitPip ? ['task'] : [])

      void (async () => {
        let runId: string | null = null
        try {
          let activeRunId: string
          let lastEventId: number | undefined

          if (pendingClarification) {
            await replyToRun(pendingClarification.runId, workflowMessage, {
              signal: controller.signal,
            })

            if (controller.signal.aborted) return

            activeRunId = pendingClarification.runId
            lastEventId = pendingClarification.lastEventId
            runId = activeRunId

            updateMessageById(mokiMsgId, (m) => ({
              ...m,
              runStatus: 'running',
              error: undefined,
            }))
          } else {
            const created = await createRun(workflowMessage, { signal: controller.signal })

            if (controller.signal.aborted) return

            activeRunId = created.run_id
            runId = activeRunId

            updateMessageById(mokiMsgId, (m) => ({
              ...m,
              runId: activeRunId,
              runStatus: created.status,
            }))
          }

          await streamRunEvents(activeRunId, {
            signal: controller.signal,
            lastEventId,
            onEvent: (event) => {
              if (controller.signal.aborted) {
                return
              }

              if (event.type === 'needs_clarification') {
                pendingClarificationRef.current = {
                  runId: activeRunId,
                  mokiMsgId,
                  lastEventId: event.seq,
                }
              }

              if (
                event.type === 'plan_saved' ||
                event.type === 'final_response_ready' ||
                event.type === 'run_failed' ||
                event.type === 'run_cancelled' ||
                event.type === 'proposal_ready'
              ) {
                pendingClarificationRef.current = null
              }

              updateMessageById(mokiMsgId, (m) => {
                const updated = applyEventToMessage(m, event)
                const timeline = deriveExecutionTimeline(updated.events, updated.runStatus)
                if (activeStreamRef.current === controller) {
                  if (
                    event.type === 'proposal_ready' ||
                    event.type === 'plan_saved' ||
                    event.type === 'final_response_ready' ||
                    event.type === 'run_failed' ||
                    event.type === 'run_cancelled' ||
                    event.type === 'needs_clarification'
                  ) {
                    setThinking(null)
                  } else {
                    setThinking(timeline.activeAgents)
                  }
                }
                return updated
              })

              if (
                event.type === 'plan_saved' ||
                event.type === 'final_response_ready' ||
                event.type === 'proposal_ready' ||
                event.type === 'notification_created' ||
                event.type === 'run_failed'
              ) {
                void refreshWorkspace()
                void refreshNotifications()
              }
            },
          })
        } catch (err) {
          if (controller.signal.aborted || isAbortError(err)) {
            return
          }

          const errorMessage = formatWorkflowError(err)
          updateMessageById(mokiMsgId, (m) => ({
            ...m,
            runId: m.runId ?? runId ?? undefined,
            runStatus:
              m.runStatus === 'awaiting_approval' || m.runStatus === 'completed'
                ? m.runStatus
                : 'failed',
            error: errorMessage,
          }))
        } finally {
          if (activeStreamRef.current === controller) {
            setThinking(null)
            activeStreamRef.current = null
          }
          inFlightRef.current = false
        }
      })()
    },
    [refreshWorkspace, refreshNotifications],
  )

  const submitApproval = useCallback(
    (messageId: string, decision: ApprovalDecision) => {
      if (approvingIdsRef.current.has(messageId)) return

      const targetMsg = messagesRef.current.find((m) => m.id === messageId)
      if (!targetMsg || targetMsg.runStatus !== 'awaiting_approval' || targetMsg.approvalDecision) {
        return
      }

      const updateTarget = (updater: (msg: ChatMessage) => ChatMessage) => {
        setMessages((prev) => prev.map((m) => (m.id === messageId ? updater(m) : m)))
      }

      if (targetMsg.sunnyProposalId) {
        const proposalId = targetMsg.sunnyProposalId
        approvingIdsRef.current.add(messageId)
        updateTarget((m) => ({ ...m, approvalSubmitting: true, error: undefined }))

        void (async () => {
          try {
            const res = await approveSunnyWeeklyPlan(proposalId, decision)
            setWeeklyPlan(null)
            updateTarget((m) => ({
              ...m,
              approvalSubmitting: false,
              approvalDecision: decision,
              runStatus: res.status === 'approved' ? 'completed' : 'failed',
              text:
                res.status === 'approved'
                  ? `Weekly plan approved and applied (${res.updated_tasks ?? 0} task(s) scheduled).`
                  : 'Weekly plan rejected — no schedule changes were made.',
              error: undefined,
            }))
            await Promise.all([refreshWorkspace(), refreshNotifications()])
          } catch (err) {
            updateTarget((m) => ({
              ...m,
              approvalSubmitting: false,
              error: formatWorkflowError(err),
            }))
          } finally {
            approvingIdsRef.current.delete(messageId)
          }
        })()
        return
      }

      const runId = targetMsg.runId
      const proposalId = getProposalIdFromEvents(targetMsg.events)
      if (!runId || !proposalId) {
        return
      }

      approvingIdsRef.current.add(messageId)
      updateTarget((m) => ({ ...m, approvalSubmitting: true, error: undefined }))

      const lastSeq = (targetMsg.events ?? []).reduce((max, evt) => Math.max(max, evt.seq), 0)

      void (async () => {
        try {
          const confirmed = await approveProposal(runId, proposalId, decision)

          updateTarget((m) => ({
            ...m,
            approvalSubmitting: false,
            approvalDecision: confirmed.decision,
            runStatus: confirmed.status,
            error: undefined,
          }))

          try {
            await streamRunEvents(runId, {
              lastEventId: lastSeq > 0 ? lastSeq : undefined,
              onEvent: (event) => {
                updateTarget((m) => applyEventToMessage(m, event))
              },
            })
          } catch {
            // Backend already confirmed the approval decision; keep confirmed status.
          }
          await Promise.all([refreshWorkspace(), refreshNotifications()])
        } catch (err) {
          updateTarget((m) => ({
            ...m,
            approvalSubmitting: false,
            error: formatWorkflowError(err),
          }))
        } finally {
          approvingIdsRef.current.delete(messageId)
        }
      })()
    },
    [refreshWorkspace, refreshNotifications],
  )

  const value = useMemo(
    () => ({
      view,
      setView,
      authUser,
      authLoading,
      signOut,
      workspaceUser,
      workspaceLoading,
      workspaceError,
      refreshWorkspace,
      tasks,
      routines,
      memories,
      activities,
      weeklyPlan,
      weeklyPlanLoading,
      toggleTask,
      addTask,
      editTask,
      removeTask,
      addRoutine,
      removeRoutine,
      addMemory,
      editMemory,
      uploadKnowledgeDoc,
      removeMemory,
      generateWeeklyPlan,
      clearWeeklyPlan,
      resolveWeeklyPlan,
      connectOrgMail,
      disconnectOrgMail,
      proposeFromOrgEmail,
      syncGmailSchedule,
      notifications,
      unreadCount,
      notificationsLoading,
      notificationsError,
      refreshNotifications,
      markNotificationAsRead,
      markAllNotificationsAsRead,
      removeNotification,
      messages,
      thinking,
      sendMessage,
      cancelActiveRun,
      submitApproval,
      clearChat,
      chatHistoryLoading,
      loadChatHistory,
      profile,
      profileLoading,
      profileError,
      onboardingStep,
      onboardingLoading,
      onboardingSubmitting,
      onboardingError,
      onboardingDismissedBanner,
      dismissOnboardingBanner,
      profileModalOpen,
      setProfileModalOpen,
      refreshProfile,
      saveProfileUpdates,
      answerOnboarding,
      goBackOnboarding,
      skipOnboarding,
      restartOnboarding,
      resumeOnboarding,
      progressionState,
      progressionLoading,
      progressionError,
      mokiStudioOpen,
      setMokiStudioOpen,
      openMokiStudioWithWave,
      previewTheme,
      setPreviewTheme,
      mokiCosmetics,
      refreshProgression,
      startFocus,
      completeFocus,
      abandonFocus,
      spinWheel,
      claimDailyTargetReward,
      claimWeeklyChallengeReward,
      buyCatalogItem,
      equipMokiItems,
      unlockSage,
      submitReferralCode,
    }),
    [
      view,
      setView,
      authUser,
      authLoading,
      signOut,
      workspaceUser,
      workspaceLoading,
      workspaceError,
      refreshWorkspace,
      tasks,
      routines,
      memories,
      activities,
      weeklyPlan,
      weeklyPlanLoading,
      toggleTask,
      addTask,
      editTask,
      removeTask,
      addRoutine,
      removeRoutine,
      addMemory,
      editMemory,
      uploadKnowledgeDoc,
      removeMemory,
      generateWeeklyPlan,
      clearWeeklyPlan,
      resolveWeeklyPlan,
      connectOrgMail,
      disconnectOrgMail,
      proposeFromOrgEmail,
      syncGmailSchedule,
      notifications,
      unreadCount,
      notificationsLoading,
      notificationsError,
      refreshNotifications,
      markNotificationAsRead,
      markAllNotificationsAsRead,
      removeNotification,
      messages,
      thinking,
      sendMessage,
      cancelActiveRun,
      submitApproval,
      clearChat,
      chatHistoryLoading,
      loadChatHistory,
      profile,
      profileLoading,
      profileError,
      onboardingStep,
      onboardingLoading,
      onboardingSubmitting,
      onboardingError,
      onboardingDismissedBanner,
      dismissOnboardingBanner,
      profileModalOpen,
      refreshProfile,
      saveProfileUpdates,
      answerOnboarding,
      goBackOnboarding,
      skipOnboarding,
      restartOnboarding,
      resumeOnboarding,
      progressionState,
      progressionLoading,
      progressionError,
      mokiStudioOpen,
      openMokiStudioWithWave,
      previewTheme,
      mokiCosmetics,
      refreshProgression,
      startFocus,
      completeFocus,
      abandonFocus,
      spinWheel,
      claimDailyTargetReward,
      claimWeeklyChallengeReward,
      buyCatalogItem,
      equipMokiItems,
      unlockSage,
      submitReferralCode,
    ],
  )

  return <MokiContext.Provider value={value}>{children}</MokiContext.Provider>
}

export function useMoki() {
  const ctx = useContext(MokiContext)
  if (!ctx) throw new Error('useMoki must be used inside MokiProvider')
  return ctx
}
