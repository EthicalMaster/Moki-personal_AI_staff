export type RunStatus =
  | 'queued'
  | 'running'
  | 'awaiting_approval'
  | 'completed'
  | 'failed'
  | 'cancelled'

export type EventType =
  | 'change_understood'
  | 'conflict_found'
  | 'proposal_ready'
  | 'plan_saved'
  | 'run_failed'
  | 'needs_clarification'
  | 'request_understood'
  | 'execution_plan_created'
  | 'delegation_started'
  | 'specialist_started'
  | 'specialist_completed'
  | 'specialist_failed'
  | 'review_started'
  | 'review_passed'
  | 'revision_requested'
  | 'final_response_ready'
  | 'notification_created'
  | 'run_cancelled'

export type SpecialistKey = 'scout' | 'echo' | 'pip' | 'sunny'

export type CreateRunRequest = {
  message: string
}

export type CreateRunResponse = {
  run_id: string
  status: RunStatus
  created_at: string
}

export type CancelRunResponse = {
  run_id: string
  status: RunStatus
  cancelled: boolean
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
  agent?: string
  agent_label?: string
  task_id?: string
  attempt_number?: number
  goal?: string
  summary?: string
  answer?: string
  question?: string
  reason?: string
  input_message?: string
  target_task_id?: string
  proposal_id?: string
  proposal_kind?: 'pip_clash' | 'sunny_weekly_plan'
  proposed_slot?: ProposedSlot
  plan?: SunnyWeeklyPlanResponse['plan']
  sources?: AgentSource[]
  required_agents?: SpecialistKey[]
  passed_review?: boolean
  incomplete_warnings?: string[]
  issues?: string[]
  revision_instructions?: string[]
  quality_score?: number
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

export type NotificationType =
  | 'task_created'
  | 'task_completed'
  | 'schedule_updated'
  | 'approval_required'
  | 'agent_started'
  | 'agent_completed'
  | 'agent_failed'
  | 'review_revision'
  | 'orchestration_completed'
  | 'orchestration_failed'
  | 'system'

export type NotificationItem = {
  id: string
  user_id: string
  type: NotificationType
  title: string
  message: string
  read: boolean
  created_at: string
  related_run_id?: string | null
  related_task_id?: string | null
  metadata: Record<string, unknown>
}

export type NotificationListResponse = {
  notifications: NotificationItem[]
  unread_count: number
}
