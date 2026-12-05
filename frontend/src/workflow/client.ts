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
  CreateRunRequest,
  CreateRunResponse,
  ErrorResponse,
  EventType,
  MemoryCategory,
  RunEvent,
  SunnyApprovalResponse,
  SunnyWeeklyPlanResponse,
  WorkspaceStateResponse,
} from './types'

const VALID_EVENT_TYPES: ReadonlySet<EventType> = new Set([
  'change_understood',
  'conflict_found',
  'proposal_ready',
  'plan_saved',
  'run_failed',
  'needs_clarification',])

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
  const isDevelopment = process.env.NODE_ENV === 'development'
  const localDevAuthEnabled = process.env.NEXT_PUBLIC_ENABLE_LOCAL_DEV_AUTH === 'true'

  if (!isDevelopment || !localDevAuthEnabled) {
    return {}
  }

  const devUserId = process.env.NEXT_PUBLIC_DEV_USER_ID?.trim() ?? ''
  if (!devUserId) {
    throw new WorkflowConfigError(
      'Local development authentication is enabled (NEXT_PUBLIC_ENABLE_LOCAL_DEV_AUTH=true), but NEXT_PUBLIC_DEV_USER_ID is missing. Set NEXT_PUBLIC_DEV_USER_ID in frontend/.env.local.',
    )
  }

  return {
    Authorization: `Bearer dev:${devUserId}`,
  }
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
  options: CreateRunOptions = {},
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
    body: JSON.stringify({ start_date: startDate ?? null }),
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

export async function fetchWorkspaceState(
  options: CreateRunOptions = {},
): Promise<WorkspaceStateResponse> {
  const baseUrl = getApiBaseUrl()
  const authHeaders = getAuthHeaders()

  const response = await fetch(`${baseUrl}/workspace/state`, {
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
      task_type: 'flexible',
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
  patch: { status?: 'pending' | 'completed'; title?: string },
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
    // Normalize standalone \r to \n only when not followed by more data, or split on \r\n and \n.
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
