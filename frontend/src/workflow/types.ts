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

export type ApprovalDecision = 'approve' | 'reject'

export type ApprovalRequest = {
  proposal_id: string
  decision: ApprovalDecision
}

export type ApprovalResponse = {
  run_id: string
  proposal_id: string
  decision: ApprovalDecision
  status: RunStatus
  idempotent_replay: boolean
}

export type AgentName = 'scout' | 'echo'

export type AgentSource = {
  title: string
  url: string
  content: string
}

export type AgentExecuteRequest = {
  agent: AgentName
  message: string
}

export type AgentExecuteResponse = {
  agent: AgentName
  answer: string
  sources: AgentSource[]
}

export type SunnyScheduledTask = {
  id?: string
  title: string
  priority?: string
  start: string
  end: string
  duration_minutes?: number
  date?: string
}

export type SunnyWeeklyPlanResponse = {
  proposal_id: string
  plan: {
    week_start: string
    week_end: string
    scheduled_tasks: SunnyScheduledTask[]
    unscheduled_tasks: Array<{ id?: string; title: string; reason: string }>
    requires_approval: boolean
    applied: boolean
  }
  requires_approval: boolean
  applied: boolean
}

export type SunnyApprovalResponse = {
  proposal_id: string
  status: 'approved' | 'rejected'
  applied: boolean
  updated_tasks?: number
}

export type AgentRoleId = 'research' | 'planner' | 'task' | 'communication'

export type BackendTask = {
  id: string
  title: string
  note?: string | null
  start?: string | null
  end?: string | null
  duration_minutes?: number | null
  deadline?: string | null
  due_label?: string | null
  priority?: string
  task_type?: 'fixed' | 'flexible'
  agent?: AgentRoleId
  status?: string
  created_at?: string
}

export type BackendRoutine = {
  id: string
  title: string
  days: string[]
  start_time: string
  end_time: string
}

export type MemoryCategory = 'Preferences' | 'People' | 'Goals' | 'Routines'

export type BackendMemory = {
  id: string
  category: MemoryCategory
  text: string
  created_at: string
}

export type BackendActivity = {
  id: string
  agent: AgentRoleId
  text: string
  created_at: string
}

export type WorkspaceStateResponse = {
  user_id: string
  tasks: BackendTask[]
  routines: BackendRoutine[]
  memories: BackendMemory[]
  activities: BackendActivity[]
}
