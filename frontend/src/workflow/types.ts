export type RunStatus = 'queued' | 'running' | 'awaiting_approval' | 'completed' | 'failed'

export type EventType =
  | 'change_understood'
  | 'conflict_found'
  | 'proposal_ready'
  | 'plan_saved'
  | 'run_failed'
  | 'needs_clarification'

export type CreateRunRequest = {
  message: string
}

export type CreateRunResponse = {
  run_id: string
  status: RunStatus
  created_at: string
}

export type ProposedSlot = {
  timezone?: string
  day?: string
  start?: string
  duration_minutes?: number
  [key: string]: unknown
}

export type RunEventData = Record<string, unknown> & {
  synthetic?: boolean
  label?: string
  summary?: string
  question?: string
  reason?: string
  input_message?: string
  target_task_id?: string
  task_id?: string
  proposal_id?: string
  proposed_slot?: ProposedSlot
  requires_approval?: boolean
}

export type RunEvent = {
  run_id: string
  seq: number
  type: EventType
  data: RunEventData
}

export type ErrorDetail = {
  code: string
  message: string
  details?: unknown
}

export type ErrorResponse = {
  error: ErrorDetail
}
