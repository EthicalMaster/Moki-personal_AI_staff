import type { AgentRoleId } from './types.ts'
import type { RunEvent, RunStatus } from './types.ts'

export type SpecialistStepStatus =
  | 'pending'
  | 'running'
  | 'under_review'
  | 'revision_requested'
  | 'accepted'
  | 'completed'
  | 'failed'
  | 'cancelled'

export type TimelineTaskStep = {
  taskId: string
  agentKey: string
  roleId: AgentRoleId
  label: string
  instruction: string
  status: SpecialistStepStatus
  attemptNumber: number
  summary?: string
  reviewSummary?: string
  issues?: string[]
  passedReview?: boolean
  error?: string
}

export type ExecutionTimelineState = {
  goal?: string
  understoodSummary?: string
  executionMode?: string
  selectedAgents: AgentRoleId[]
  tasks: TimelineTaskStep[]
  activeAgents: AgentRoleId[]
  latestNarration?: string
  contextSources?: Array<{ source: string; count?: number; detail?: string }>
  phaseLabel?: string
  isComplete: boolean
  hasRevisions: boolean
  isPartiallyCompleted?: boolean
}

export function mapSpecialistToRoleId(raw?: string): AgentRoleId | null {
  if (!raw) return null
  const lower = raw.toLowerCase()
  if (lower.includes('scout') || lower === 'research') return 'research'
  if (lower.includes('sunny') || lower === 'planner') return 'planner'
  if (lower.includes('pip') || lower === 'task') return 'task'
  if (lower.includes('echo') || lower === 'communication') return 'communication'
  return null
}

function specialistDisplayLabel(raw?: string): string {
  if (!raw) return 'Specialist'
  const lower = raw.toLowerCase()
  if (lower.includes('scout') || lower === 'research') return 'Scout'
  if (lower.includes('sunny') || lower === 'planner') return 'Sunny'
  if (lower.includes('pip') || lower === 'task') return 'Pip'
  if (lower.includes('echo') || lower === 'communication') return 'Echo'
  return raw
}

export function deriveExecutionTimeline(
  events: RunEvent[] | undefined,
  runStatus?: RunStatus,
): ExecutionTimelineState {
  const ordered = [...(events ?? [])].sort((a, b) => a.seq - b.seq)
  const taskMap = new Map<string, TimelineTaskStep>()
  const selectedSet = new Set<AgentRoleId>()
  let goal: string | undefined
  let understoodSummary: string | undefined
  let executionMode: string | undefined
  let latestNarration: string | undefined
  let hasRevisions = false
  let contextSources: ExecutionTimelineState['contextSources']
  let phaseLabel: string | undefined
  let isPartiallyCompleted = false

  for (const evt of ordered) {
    const data = evt.data

    if (typeof data.summary === 'string' && data.summary.trim()) {
      latestNarration = data.summary.trim()
    }

    switch (evt.type) {
      case 'request_understood': {
        phaseLabel = 'Understanding request'
        if (typeof data.summary === 'string' && data.summary.trim()) {
          understoodSummary = data.summary.trim()
        }
        if (Array.isArray(data.context_sources)) {
          contextSources = data.context_sources
            .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
            .map((item) => ({
              source: typeof item.source === 'string' ? item.source : 'context',
              count: typeof item.count === 'number' ? item.count : undefined,
              detail: typeof item.detail === 'string' ? item.detail : undefined,
            }))
        }
        break
      }

      case 'context_retrieved': {
        phaseLabel = 'Context retrieved'
        if (Array.isArray(data.context_sources)) {
          contextSources = data.context_sources
            .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
            .map((item) => ({
              source: typeof item.source === 'string' ? item.source : 'context',
              count: typeof item.count === 'number' ? item.count : undefined,
              detail: typeof item.detail === 'string' ? item.detail : undefined,
            }))
        }
        break
      }

      case 'waiting_for_approval': {
        phaseLabel = 'Waiting for approval'
        break
      }

      case 'applying_changes': {
        phaseLabel = 'Applying approved change'
        break
      }

      case 'partially_completed': {
        phaseLabel = 'Partially completed'
        isPartiallyCompleted = true
        break
      }

      case 'execution_plan_created': {
        if (typeof data.goal === 'string' && data.goal.trim()) {
          goal = data.goal.trim()
        }
        if (Array.isArray(data.required_agents)) {
          for (const a of data.required_agents) {
            const roleId = typeof a === 'string' ? mapSpecialistToRoleId(a) : null
            if (roleId) selectedSet.add(roleId)
          }
        }
        if (Array.isArray(data.tasks)) {
          for (const rawTask of data.tasks) {
            if (!rawTask || typeof rawTask !== 'object') continue
            const t = rawTask as Record<string, unknown>
            const taskId = typeof t.task_id === 'string' ? t.task_id : ''
            const rawAgent = typeof t.assigned_agent === 'string' ? t.assigned_agent : ''
            const roleId = mapSpecialistToRoleId(rawAgent)
            if (!taskId || !roleId) continue
            selectedSet.add(roleId)
            taskMap.set(taskId, {
              taskId,
              agentKey: rawAgent,
              roleId,
              label:
                typeof t.agent_label === 'string' && t.agent_label.trim()
                  ? t.agent_label.trim()
                  : specialistDisplayLabel(rawAgent),
              instruction: typeof t.instruction === 'string' ? t.instruction : '',
              status: 'pending',
              attemptNumber: 1,
            })
          }
        }
        break
      }

      case 'delegation_started': {
        if (typeof data.execution_mode === 'string') {
          executionMode = data.execution_mode
        }
        break
      }

      case 'specialist_started': {
        const taskId = typeof data.task_id === 'string' ? data.task_id : `evt-${evt.seq}`
        const rawAgent = typeof data.agent === 'string' ? data.agent : ''
        const roleId = mapSpecialistToRoleId(rawAgent) ?? 'task'
        selectedSet.add(roleId)
        const existing = taskMap.get(taskId)
        const attempt =
          typeof data.attempt_number === 'number' && data.attempt_number >= 1
            ? data.attempt_number
            : existing?.attemptNumber ?? 1
        taskMap.set(taskId, {
          taskId,
          agentKey: rawAgent || existing?.agentKey || roleId,
          roleId,
          label:
            typeof data.agent_label === 'string' && data.agent_label.trim()
              ? data.agent_label.trim()
              : existing?.label ?? specialistDisplayLabel(rawAgent),
          instruction:
            typeof data.instruction === 'string' && data.instruction.trim()
              ? data.instruction
              : existing?.instruction ?? '',
          status: 'running',
          attemptNumber: attempt,
          summary: typeof data.summary === 'string' ? data.summary : existing?.summary,
          reviewSummary: existing?.reviewSummary,
          issues: existing?.issues,
        })
        break
      }

      case 'review_started': {
        const taskId = typeof data.task_id === 'string' ? data.task_id : ''
        const existing = taskMap.get(taskId)
        if (existing) {
          existing.status = 'under_review'
          if (typeof data.summary === 'string') existing.summary = data.summary
        }
        break
      }

      case 'review_passed': {
        const taskId = typeof data.task_id === 'string' ? data.task_id : ''
        const existing = taskMap.get(taskId)
        if (existing) {
          existing.status = 'accepted'
          existing.passedReview = true
          if (typeof data.summary === 'string') existing.reviewSummary = data.summary
        }
        break
      }

      case 'revision_requested': {
        hasRevisions = true
        const taskId = typeof data.task_id === 'string' ? data.task_id : ''
        const existing = taskMap.get(taskId)
        if (existing) {
          existing.status = 'revision_requested'
          if (Array.isArray(data.issues)) {
            existing.issues = data.issues.filter((x): x is string => typeof x === 'string')
          }
          if (typeof data.summary === 'string') existing.reviewSummary = data.summary
        }
        break
      }

      case 'specialist_completed': {
        const taskId = typeof data.task_id === 'string' ? data.task_id : ''
        const existing = taskMap.get(taskId)
        if (existing) {
          const passed = data.passed_review === true || existing.passedReview === true
          existing.status = passed ? 'accepted' : 'completed'
          existing.passedReview = data.passed_review === false ? false : passed
          if (typeof data.summary === 'string') existing.summary = data.summary
          if (Array.isArray(data.issues)) {
            existing.issues = data.issues.filter((x): x is string => typeof x === 'string')
          }
        }
        break
      }

      case 'specialist_failed': {
        const taskId = typeof data.task_id === 'string' ? data.task_id : ''
        const existing = taskMap.get(taskId)
        if (existing) {
          existing.status = 'failed'
          existing.error = typeof data.reason === 'string' ? data.reason : 'Task failed.'
        }
        break
      }

      case 'change_understood': {
        selectedSet.add('task')
        if (!understoodSummary && typeof data.summary === 'string') {
          understoodSummary = data.summary
        }
        if (!taskMap.has('pip-direct')) {
          taskMap.set('pip-direct', {
            taskId: 'pip-direct',
            agentKey: 'pip',
            roleId: 'task',
            label: 'Pip',
            instruction: typeof data.summary === 'string' ? data.summary : 'Schedule task',
            status: 'running',
            attemptNumber: 1,
          })
        }
        break
      }

      case 'conflict_found': {
        selectedSet.add('task')
        const pip = taskMap.get('pip-direct')
        if (pip) {
          pip.summary = typeof data.reason === 'string' ? data.reason : 'Scheduling conflict detected.'
        }
        break
      }

      case 'proposal_ready': {
        const roleId = mapSpecialistToRoleId(typeof data.agent === 'string' ? data.agent : 'pip') ?? 'task'
        selectedSet.add(roleId)
        const pip = taskMap.get('pip-direct')
        if (pip) {
          pip.status = 'completed'
          pip.summary = 'Proposal ready — awaiting your approval.'
        }
        break
      }

      case 'plan_saved': {
        const pip = taskMap.get('pip-direct')
        if (pip) {
          pip.status = 'accepted'
          pip.passedReview = true
        }
        break
      }

      case 'run_cancelled': {
        for (const step of taskMap.values()) {
          if (step.status === 'pending' || step.status === 'running' || step.status === 'under_review') {
            step.status = 'cancelled'
          }
        }
        break
      }

      case 'run_failed': {
        for (const step of taskMap.values()) {
          if (step.status === 'running' || step.status === 'under_review') {
            step.status = 'failed'
            step.error = typeof data.reason === 'string' ? data.reason : 'Run failed.'
          }
        }
        break
      }
    }
  }

  const tasks = Array.from(taskMap.values())
  const activeSet = new Set<AgentRoleId>()
  for (const step of tasks) {
    if (
      step.status === 'running' ||
      step.status === 'under_review' ||
      step.status === 'revision_requested'
    ) {
      activeSet.add(step.roleId)
    }
  }

  const isComplete =
    runStatus === 'completed' ||
    runStatus === 'failed' ||
    runStatus === 'cancelled' ||
    runStatus === 'awaiting_approval'

  return {
    goal,
    understoodSummary,
    executionMode,
    selectedAgents: Array.from(selectedSet),
    tasks,
    activeAgents: isComplete ? [] : Array.from(activeSet),
    latestNarration,
    contextSources,
    phaseLabel,
    isComplete,
    hasRevisions,
    isPartiallyCompleted,
  }
}
