import { getActiveAuthHeaders, isLocalDevAuthEnabled } from '@/lib/auth'
import type {
  AgentExecuteRequest,
  AgentExecuteResponse,
  AgentName,
  AgentRoleId,
  ApprovalDecision,
  ApprovalRequest,
  ApprovalResponse,
  BackendMemory,
  BackendRoutine,
  BackendTask,
  CancelRunResponse,
  CreateRunRequest,
  CreateRunResponse,
  ErrorResponse,
  EventType,
  MemoryCategory,
  NotificationItem,
  NotificationListResponse,
  OnboardingStepResponse,
  PrimaryFocus,
  ProgressionStateResponse,
  ReferralEventRecord,
  RunDetailResponse,
  RunEvent,
  RunListResponse,
  SpinPrizeResponse,
  SunnyApprovalResponse,
  SunnyWeeklyPlanResponse,
  UpdateProfileRequest,
  UserProfileRecord,
  UserProgressionRecord,
  WorkspaceStateResponse,
} from './types'

const VALID_EVENT_TYPES: ReadonlySet<EventType> = new Set([
  'change_understood',
  'conflict_found',
  'proposal_ready',
  'plan_saved',
  'run_failed',
  'needs_clarification',
  'request_understood',
  'execution_plan_created',
  'delegation_started',
  'specialist_started',
  'specialist_completed',
  'specialist_failed',
  'review_started',
  'review_passed',
  'revision_requested',
  'final_response_ready',
  'notification_created',
  'run_cancelled',
])

export class WorkflowConfigError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'WorkflowConfigError'
  }
}

export class WorkflowApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: unknown

  constructor(options: { status: number; code: string; message: string; details?: unknown }) {
    super(options.message)
    this.name = 'WorkflowApiError'
    this.status = options.status
    this.code = options.code
    this.details = options.details
  }
}

export type CreateRunOptions = {
  signal?: AbortSignal
}

export type StreamRunEventsOptions = {
  signal?: AbortSignal
  lastEventId?: number
  onEvent: (event: RunEvent) => void
}

function getApiBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_BASE_URL?.trim() ?? ''
  if (!raw) {
    throw new WorkflowConfigError(
      'NEXT_PUBLIC_API_BASE_URL is not configured. Set it in frontend/.env.local (see frontend/.env.local.example).',
    )
  }
  return raw.replace(/\/+$/, '')
}

function getAuthHeaders(): Record<string, string> {
  const activeHeaders = getActiveAuthHeaders()
  if (activeHeaders.Authorization) {
    return activeHeaders
  }

  if (isLocalDevAuthEnabled()) {
    throw new WorkflowConfigError(
      'Local development authentication is enabled (NEXT_PUBLIC_ENABLE_LOCAL_DEV_AUTH=true), but NEXT_PUBLIC_DEV_USER_ID is missing. Sign in on /login or set NEXT_PUBLIC_DEV_USER_ID in frontend/.env.local.',
    )
  }

  return {}
}

function isErrorResponse(value: unknown): value is ErrorResponse {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  if (!record.error || typeof record.error !== 'object') return false
  const err = record.error as Record<string, unknown>
  return typeof err.code === 'string' && typeof err.message === 'string'
}

async function parseErrorResponse(response: Response): Promise<WorkflowApiError> {
  const fallbackMessage = response.statusText
    ? `Request failed (${response.status} ${response.statusText}).`
    : `Request failed with status ${response.status}.`

  try {
    const body: unknown = await response.json()
    if (isErrorResponse(body)) {
      return new WorkflowApiError({
        status: response.status,
        code: body.error.code,
        message: body.error.message,
        details: body.error.details,
      })
    }
  } catch {
    // Non-JSON error body; fall through to generic status error.
  }

  return new WorkflowApiError({
    status: response.status,
    code: 'http_error',
    message: fallbackMessage,
  })
}

let activeWarmUpPromise: Promise<boolean> | null = null

export async function warmUpBackend(): Promise<boolean> {
  if (typeof window === 'undefined') return false
  let baseUrl = ''
  try {
    baseUrl = getApiBaseUrl()
  } catch {
    return false
  }
  if (activeWarmUpPromise) return activeWarmUpPromise

  activeWarmUpPromise = (async () => {
    const controller = new AbortController()
    const timeoutId = window.setTimeout(() => controller.abort(), 45000)
    try {
      const resp = await fetch(`${baseUrl}/health`, {
        method: 'GET',
        cache: 'no-store',
        signal: controller.signal,
      })
      return resp.ok
    } catch {
      return false
    } finally {
      window.clearTimeout(timeoutId)
      window.setTimeout(() => {
        activeWarmUpPromise = null
      }, 15000)
    }
  })()

  return activeWarmUpPromise
}

export type BackendHealthResult = {
  ok: boolean
  apiBaseUrl: string
  status?: string
  env?: string
  storage?: string
  latencyMs: number
  error?: string
}

export async function checkBackendHealth(): Promise<BackendHealthResult> {
  const started = typeof performance !== 'undefined' ? performance.now() : Date.now()
  let baseUrl = ''
  try {
    baseUrl = getApiBaseUrl()
  } catch (err) {
    return {
      ok: false,
      apiBaseUrl: '',
      latencyMs: 0,
      error: err instanceof Error ? err.message : 'Backend URL not configured.',
    }
  }

  try {
    const resp = await fetch(`${baseUrl}/health`, {
      method: 'GET',
      cache: 'no-store',
    })
    const latencyMs = Math.round(
      (typeof performance !== 'undefined' ? performance.now() : Date.now()) - started,
    )
    if (!resp.ok) {
      return {
        ok: false,
        apiBaseUrl: baseUrl,
        latencyMs,
        error: `Health endpoint returned HTTP ${resp.status}`,
      }
    }
    const data = (await resp.json()) as { status?: string; env?: string; storage?: string }
    return {
      ok: data.status === 'ok',
      apiBaseUrl: baseUrl,
      status: data.status,
      env: data.env,
      storage: data.storage,
      latencyMs,
    }
  } catch (err) {
    const latencyMs = Math.round(
      (typeof performance !== 'undefined' ? performance.now() : Date.now()) - started,
    )
    return {
      ok: false,
      apiBaseUrl: baseUrl,
      latencyMs,
      error: err instanceof Error ? err.message : 'Network connection failed.',
    }
  }
}

export async function fetchAuthMe(): Promise<{
  user_id: string
  email?: string | null
  display_name?: string | null
  provider?: string | null
  app_env: string
  storage_backend: string
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetchWithColdStartRetry(`${baseUrl}/auth/me`, {
    method: 'GET',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    user_id: string
    email?: string | null
    display_name?: string | null
    provider?: string | null
    app_env: string
    storage_backend: string
  }
}

async function fetchWithColdStartRetry(
  url: string,
  init: RequestInit,
  maxRetries = 2,
): Promise<Response> {
  const delays = [1500, 3500]
  let lastError: unknown = null

  for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
    try {
      const response = await fetch(url, init)
      if (![502, 503, 504].includes(response.status) || attempt === maxRetries) {
        return response
      }
    } catch (err) {
      lastError = err
      if (init.signal?.aborted || attempt === maxRetries) {
        throw err
      }
    }
    void warmUpBackend()
    const waitMs = delays[attempt] ?? 3500
    await new Promise<void>((resolve) => {
      if (typeof window !== 'undefined') {
        window.setTimeout(resolve, waitMs)
      } else {
        resolve()
      }
    })
  }

  throw lastError instanceof Error ? lastError : new Error('Backend request failed.')
}

export async function createRun(
  message: string,
  options: CreateRunOptions = {},
): Promise<CreateRunResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const payload: CreateRunRequest = { message }

  const response = await fetch(`${baseUrl}/runs`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(payload),
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as CreateRunResponse
}

export async function replyToRun(
  runId: string,
  message: string,
  options: CreateRunOptions = {},
): Promise<void> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(
    `${baseUrl}/runs/${encodeURIComponent(runId)}/reply`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        ...authHeaders,
      },
      body: JSON.stringify({ message }),
      signal: options.signal,
    },
  )

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }
}

export async function approveProposal(
  runId: string,
  proposalId: string,
  decision: ApprovalDecision,
  options: CreateRunOptions = {},
): Promise<ApprovalResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const payload: ApprovalRequest = {
    proposal_id: proposalId,
    decision,
  }

  const response = await fetch(
    `${baseUrl}/runs/${encodeURIComponent(runId)}/approval`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        ...authHeaders,
      },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
  )

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as ApprovalResponse
}

export async function cancelRun(
  runId: string,
  options: CreateRunOptions = {},
): Promise<CancelRunResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(
    `${baseUrl}/runs/${encodeURIComponent(runId)}/cancel`,
    {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        ...authHeaders,
      },
      signal: options.signal,
    },
  )

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as CancelRunResponse
}

export async function executeAgent(
  agent: AgentName,
  message: string,
  options: CreateRunOptions = {},
): Promise<AgentExecuteResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const payload: AgentExecuteRequest = { agent, message }

  const response = await fetch(`${baseUrl}/agents/execute`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(payload),
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as AgentExecuteResponse
}

export async function createSunnyWeeklyPlan(
  startDate?: string,
  options: CreateRunOptions & {
    horizon_days?: number
    rolling?: boolean
    allow_polite_empty?: boolean
  } = {},
): Promise<SunnyWeeklyPlanResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/sunny/weekly-plan`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify({
      start_date: startDate ?? null,
      horizon_days: options.horizon_days ?? 7,
      rolling: options.rolling ?? false,
      allow_polite_empty: options.allow_polite_empty ?? false,
    }),
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as SunnyWeeklyPlanResponse
}

export async function approveSunnyWeeklyPlan(
  proposalId: string,
  decision: ApprovalDecision,
  options: CreateRunOptions = {},
): Promise<SunnyApprovalResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(
    `${baseUrl}/sunny/weekly-plan/${encodeURIComponent(proposalId)}/approval`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        ...authHeaders,
      },
      body: JSON.stringify({ decision }),
      signal: options.signal,
    },
  )

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as SunnyApprovalResponse
}

export async function connectOrgEmail(email: string): Promise<{
  work_email: string
  work_email_kind: 'student' | 'organizational'
  personal_emails_blocked: boolean
  profile: UserProfileRecord
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/sunny/org-email/connect`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify({ email }),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    work_email: string
    work_email_kind: 'student' | 'organizational'
    personal_emails_blocked: boolean
    profile: UserProfileRecord
  }
}

export async function disconnectOrgEmail(): Promise<{
  connected: boolean
  profile: UserProfileRecord
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/sunny/org-email/connect`, {
    method: 'DELETE',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    connected: boolean
    profile: UserProfileRecord
  }
}

export async function proposeOrgEmailSchedule(payload: {
  messages?: Array<{ sender: string; subject: string; body: string }>
  ics_or_notice_text?: string
  start_date?: string
  horizon_days?: number
}): Promise<SunnyWeeklyPlanResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/sunny/org-email/propose`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as SunnyWeeklyPlanResponse
}

export type GmailOAuthStatusResponse = {
  oauth_configured: boolean
  missing_config: string[]
  scope_required: string
  work_email: string | null
  work_email_kind: 'student' | 'organizational' | null
  gmail_oauth_connected: boolean
  gmail_oauth_email: string | null
  last_history_id: string | null
  last_synced_at: string | null
  sign_in_grants_gmail: boolean
}

export async function fetchGmailOAuthStatus(): Promise<GmailOAuthStatusResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/sunny/gmail/status`, {
    headers: { Accept: 'application/json', ...authHeaders },
    cache: 'no-store',
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as GmailOAuthStatusResponse
}

export async function startGmailOAuthFlow(): Promise<{
  authorization_url: string
  state: string
  scope: string
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/sunny/gmail/oauth/start`, {
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { authorization_url: string; state: string; scope: string }
}

export async function syncGmailNotices(): Promise<{
  sync_mode: string
  fetched_notices_count: number
  last_history_id: string | null
  proposal: SunnyWeeklyPlanResponse
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/sunny/gmail/sync`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    sync_mode: string
    fetched_notices_count: number
    last_history_id: string | null
    proposal: SunnyWeeklyPlanResponse
  }
}

export async function fetchPushConfig(): Promise<{
  vapid_public_key: string | null
  push_ready: boolean
  subscribed_devices: number
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/notifications/push-config`, {
    method: 'GET',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    vapid_public_key: string | null
    push_ready: boolean
    subscribed_devices: number
  }
}

export async function registerPushSubscription(payload: {
  endpoint: string
  keys: Record<string, string>
}): Promise<{ subscribed: boolean; subscribed_devices: number }> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/notifications/push-subscribe`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { subscribed: boolean; subscribed_devices: number }
}

export async function fetchWorkspaceState(
  options: CreateRunOptions = {},
): Promise<WorkspaceStateResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetchWithColdStartRetry(`${baseUrl}/workspace/state`, {
    method: 'GET',
    headers: {
      Accept: 'application/json',
      ...authHeaders,
    },
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as WorkspaceStateResponse
}

export async function createWorkspaceTask(input: {
  title: string
  priority?: 'high' | 'medium' | 'low'
  due_label?: string
  deadline?: string | null
  start?: string | null
  end?: string | null
  task_type?: 'fixed' | 'flexible'
  duration_minutes?: number
  agent?: AgentRoleId
  note?: string
}): Promise<BackendTask> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/tasks`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify({
      ...input,
      task_type: input.start && input.end ? 'fixed' : (input.task_type ?? 'flexible'),
    }),
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { task: BackendTask }
  return data.task
}

export async function updateWorkspaceTask(
  taskId: string,
  patch: {
    status?: 'pending' | 'completed'
    title?: string
    priority?: 'P0' | 'P1' | 'P2' | 'high' | 'medium' | 'low'
    deadline?: string | null
    start?: string | null
    end?: string | null
    duration_minutes?: number | null
    note?: string | null
    due_label?: string | null
    allow_overlap?: boolean
  },
): Promise<BackendTask> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/tasks/${encodeURIComponent(taskId)}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(patch),
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { task: BackendTask }
  return data.task
}

export async function deleteWorkspaceTask(taskId: string): Promise<void> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/tasks/${encodeURIComponent(taskId)}`, {
    method: 'DELETE',
    headers: {
      Accept: 'application/json',
      ...authHeaders,
    },
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }
}

export async function createWorkspaceRoutine(input: {
  title: string
  days: string[]
  start_time: string
  end_time: string
}): Promise<BackendRoutine> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/routines`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(input),
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { routine: BackendRoutine }
  return data.routine
}

export async function deleteWorkspaceRoutine(routineId: string): Promise<void> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/routines/${encodeURIComponent(routineId)}`, {
    method: 'DELETE',
    headers: {
      Accept: 'application/json',
      ...authHeaders,
    },
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }
}

export async function createWorkspaceMemory(input: {
  category: MemoryCategory
  text: string
  memory_category?: 'profile' | 'knowledge' | 'experience' | 'conversation'
  title?: string | null
  source_type?: 'user_explicit' | 'uploaded_doc' | 'task_outcome' | 'conversation_summary' | 'ai_inferred'
  source_label?: string | null
  confidence?: 'confirmed' | 'inferred'
  agent_access?: Array<'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'>
}): Promise<BackendMemory> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/memories`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(input),
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { memory: BackendMemory }
  return data.memory
}

export async function updateWorkspaceMemory(
  memoryId: string,
  patch: {
    category?: MemoryCategory
    memory_category?: 'profile' | 'knowledge' | 'experience' | 'conversation'
    title?: string | null
    text?: string
    confidence?: 'confirmed' | 'inferred'
    agent_access?: Array<'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'>
  },
): Promise<BackendMemory> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/memories/${encodeURIComponent(memoryId)}`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(patch),
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { memory: BackendMemory }
  return data.memory
}

export async function uploadKnowledgeMaterial(input: {
  title: string
  content: string
  source_label?: string | null
  agent_access?: Array<'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'>
}): Promise<BackendMemory> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/memories/knowledge/upload`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(input),
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { memory: BackendMemory }
  return data.memory
}

export async function deleteWorkspaceMemory(memoryId: string): Promise<void> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/memories/${encodeURIComponent(memoryId)}`, {
    method: 'DELETE',
    headers: {
      Accept: 'application/json',
      ...authHeaders,
    },
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }
}

export async function fetchNotifications(
  options: CreateRunOptions & { unreadOnly?: boolean; limit?: number } = {},
): Promise<NotificationListResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const params = new URLSearchParams()
  if (options.unreadOnly) params.set('unread_only', 'true')
  if (options.limit) params.set('limit', String(options.limit))
  const qs = params.toString()

  const response = await fetchWithColdStartRetry(`${baseUrl}/notifications${qs ? `?${qs}` : ''}`, {
    method: 'GET',
    headers: {
      Accept: 'application/json',
      ...authHeaders,
    },
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  return (await response.json()) as NotificationListResponse
}

export async function fetchUnreadNotificationCount(
  options: CreateRunOptions = {},
): Promise<number> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/notifications/unread-count`, {
    method: 'GET',
    headers: {
      Accept: 'application/json',
      ...authHeaders,
    },
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { unread_count: number }
  return data.unread_count
}

export async function markNotificationRead(
  notificationId: string,
): Promise<NotificationItem> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(
    `${baseUrl}/notifications/${encodeURIComponent(notificationId)}/read`,
    {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        ...authHeaders,
      },
    },
  )

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { notification: NotificationItem }
  return data.notification
}

export async function markAllNotificationsRead(): Promise<number> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/notifications/read-all`, {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      ...authHeaders,
    },
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  const data = (await response.json()) as { updated_count: number }
  return data.updated_count
}

export async function deleteNotification(notificationId: string): Promise<void> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(
    `${baseUrl}/notifications/${encodeURIComponent(notificationId)}`,
    {
      method: 'DELETE',
      headers: {
        Accept: 'application/json',
        ...authHeaders,
      },
    },
  )

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }
}

export async function fetchProfile(): Promise<UserProfileRecord> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetchWithColdStartRetry(`${baseUrl}/profile`, {
    method: 'GET',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  const data = (await response.json()) as { profile: UserProfileRecord }
  return data.profile
}

export async function updateProfile(payload: UpdateProfileRequest): Promise<UserProfileRecord> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/profile`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  const data = (await response.json()) as { profile: UserProfileRecord }
  return data.profile
}

export async function fetchOnboardingState(): Promise<OnboardingStepResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetchWithColdStartRetry(`${baseUrl}/onboarding/state`, {
    method: 'GET',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as OnboardingStepResponse
}

export async function submitOnboardingAnswer(payload: {
  question_id?: string | null
  answer: unknown
}): Promise<OnboardingStepResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/onboarding/answer`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as OnboardingStepResponse
}

export async function onboardingBack(): Promise<OnboardingStepResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/onboarding/back`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as OnboardingStepResponse
}

export async function onboardingSkip(skipAll = false): Promise<OnboardingStepResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/onboarding/skip`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...authHeaders,
    },
    body: JSON.stringify({ skip_all: skipAll }),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as OnboardingStepResponse
}

export async function onboardingRestart(): Promise<OnboardingStepResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/onboarding/restart`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as OnboardingStepResponse
}

export async function onboardingResume(): Promise<OnboardingStepResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/onboarding/resume`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as OnboardingStepResponse
}

export async function fetchRecentRuns(
  options: CreateRunOptions & { limit?: number; includeEvents?: boolean } = {},
): Promise<RunListResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const params = new URLSearchParams()
  if (options.limit) params.set('limit', String(options.limit))
  if (options.includeEvents) params.set('include_events', 'true')
  const qs = params.toString()

  const response = await fetchWithColdStartRetry(`${baseUrl}/runs${qs ? `?${qs}` : ''}`, {
    method: 'GET',
    headers: { Accept: 'application/json', ...authHeaders },
    signal: options.signal,
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as RunListResponse
}

export async function fetchRunDetail(
  runId: string,
  options: CreateRunOptions = {},
): Promise<RunDetailResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/runs/${encodeURIComponent(runId)}`, {
    method: 'GET',
    headers: { Accept: 'application/json', ...authHeaders },
    signal: options.signal,
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as RunDetailResponse
}

export async function fetchProgressionState(): Promise<ProgressionStateResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetchWithColdStartRetry(`${baseUrl}/progression/state`, {
    method: 'GET',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as ProgressionStateResponse
}

export async function startFocusSession(payload: {
  target_minutes: number
  task_id?: string | null
  task_title?: string | null
}): Promise<{ session: import('./types').FocusSessionRecord }> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/focus/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', ...authHeaders },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { session: import('./types').FocusSessionRecord }
}

export async function completeFocusSession(sessionId: string): Promise<{
  session: import('./types').FocusSessionRecord
  progression: UserProgressionRecord
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/focus/${encodeURIComponent(sessionId)}/complete`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    session: import('./types').FocusSessionRecord
    progression: UserProgressionRecord
  }
}

export async function abandonFocusSession(sessionId: string): Promise<{
  session: import('./types').FocusSessionRecord
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/focus/${encodeURIComponent(sessionId)}/abandon`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { session: import('./types').FocusSessionRecord }
}

export async function spinCoinWheel(): Promise<SpinPrizeResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/focus/spin`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as SpinPrizeResponse
}

export async function claimDailyTarget(): Promise<{
  reward_coins: number
  progression: UserProgressionRecord
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/progression/daily-target/claim`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    reward_coins: number
    progression: UserProgressionRecord
  }
}

export async function claimWeeklyChallenge(): Promise<{
  reward_coins: number
  progression: UserProgressionRecord
}> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/progression/weekly-challenge/claim`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as {
    reward_coins: number
    progression: UserProgressionRecord
  }
}

export async function unlockCatalogItem(itemId: string): Promise<{ progression: UserProgressionRecord }> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/progression/unlock`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', ...authHeaders },
    body: JSON.stringify({ item_id: itemId }),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { progression: UserProgressionRecord }
}

export async function equipCosmetics(payload: {
  active_theme?: string
  equipped_hat?: string | null
  equipped_outfit?: string | null
  equipped_accessory?: string | null
}): Promise<{ progression: UserProgressionRecord }> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/progression/equip`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', ...authHeaders },
    body: JSON.stringify(payload),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { progression: UserProgressionRecord }
}

export async function unlockSageAgent(): Promise<{ progression: UserProgressionRecord }> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/progression/unlock-sage`, {
    method: 'POST',
    headers: { Accept: 'application/json', ...authHeaders },
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { progression: UserProgressionRecord }
}

export async function applyReferralCode(referralCode: string): Promise<{ referral: ReferralEventRecord }> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const response = await fetch(`${baseUrl}/referrals/apply`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json', ...authHeaders },
    body: JSON.stringify({ referral_code: referralCode }),
  })
  if (!response.ok) throw await parseErrorResponse(response)
  return (await response.json()) as { referral: ReferralEventRecord }
}

export type { PrimaryFocus }

function isRunEvent(value: unknown): value is RunEvent {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  return (
    typeof record.run_id === 'string' &&
    typeof record.seq === 'number' &&
    Number.isInteger(record.seq) &&
    record.seq >= 1 &&
    typeof record.type === 'string' &&
    VALID_EVENT_TYPES.has(record.type as EventType) &&
    typeof record.data === 'object' &&
    record.data !== null
  )
}

type SseBlockState = {
  id?: string
  event?: string
  dataLines: string[]
}

function createEmptySseBlock(): SseBlockState {
  return { dataLines: [] }
}

function dispatchSseBlock(
  block: SseBlockState,
  seenSeqs: Set<number>,
  onEvent: (event: RunEvent) => void,
): void {
  if (block.dataLines.length === 0) {
    return
  }

  const rawData = block.dataLines.join('\n')
  if (!rawData) {
    return
  }

  let parsed: unknown
  try {
    parsed = JSON.parse(rawData)
  } catch {
    return
  }

  if (!isRunEvent(parsed)) {
    return
  }

  if (block.event && VALID_EVENT_TYPES.has(block.event as EventType) && parsed.type !== block.event) {
    return
  }

  if (seenSeqs.has(parsed.seq)) {
    return
  }

  seenSeqs.add(parsed.seq)
  onEvent(parsed)
}

export async function streamRunEvents(
  runId: string,
  options: StreamRunEventsOptions,
): Promise<void> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()
  const headers: Record<string, string> = {
    Accept: 'text/event-stream',
    'Cache-Control': 'no-cache',
    ...authHeaders,
  }

  if (options.lastEventId !== undefined && Number.isInteger(options.lastEventId) && options.lastEventId > 0) {
    headers['Last-Event-ID'] = String(options.lastEventId)
  }

  const response = await fetch(`${baseUrl}/runs/${encodeURIComponent(runId)}/events`, {
    method: 'GET',
    headers,
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseErrorResponse(response)
  }

  if (!response.body) {
    throw new Error('SSE response did not include a readable body stream.')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  const seenSeqs = new Set<number>()
  let buffer = ''
  let block = createEmptySseBlock()

  const processLine = (rawLine: string) => {
    const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine

    if (line === '') {
      dispatchSseBlock(block, seenSeqs, options.onEvent)
      block = createEmptySseBlock()
      return
    }

    // Ignore SSE comments such as ": keepalive".
    if (line.startsWith(':')) {
      return
    }

    const colonIndex = line.indexOf(':')
    const field = colonIndex === -1 ? line : line.slice(0, colonIndex)
    let value = colonIndex === -1 ? '' : line.slice(colonIndex + 1)
    if (value.startsWith(' ')) {
      value = value.slice(1)
    }

    if (field === 'id') {
      if (!value.includes('\0')) {
        block.id = value
      }
    } else if (field === 'event') {
      block.event = value
    } else if (field === 'data') {
      block.dataLines.push(value)
    }
  }

  const drainCompleteLines = () => {
    let newlineIndex = buffer.search(/\r\n|\n/)
    while (newlineIndex !== -1) {
      const line = buffer.slice(0, newlineIndex)
      const sepLength = buffer[newlineIndex] === '\r' && buffer[newlineIndex + 1] === '\n' ? 2 : 1
      buffer = buffer.slice(newlineIndex + sepLength)
      processLine(line)
      newlineIndex = buffer.search(/\r\n|\n/)
    }
  }

  try {
    while (true) {
      if (options.signal?.aborted) {
        return
      }
      const { value, done } = await reader.read()
      if (done) {
        break
      }
      buffer += decoder.decode(value, { stream: true })
      drainCompleteLines()
    }

    buffer += decoder.decode()
    if (buffer.includes('\r') && !buffer.includes('\n')) {
      buffer = buffer.replace(/\r/g, '\n')
    }
    drainCompleteLines()
    if (buffer.length > 0) {
      processLine(buffer)
      buffer = ''
    }
    dispatchSseBlock(block, seenSeqs, options.onEvent)
  } finally {
    try {
      await reader.cancel()
    } catch {
      // Ignore cancel errors when stream already closed or aborted.
    }
    reader.releaseLock()
  }
}
