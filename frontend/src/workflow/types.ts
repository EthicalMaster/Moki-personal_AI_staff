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
  | 'context_retrieved'
  | 'execution_plan_created'
  | 'delegation_started'
  | 'specialist_started'
  | 'specialist_completed'
  | 'specialist_failed'
  | 'review_started'
  | 'review_passed'
  | 'revision_requested'
  | 'waiting_for_approval'
  | 'applying_changes'
  | 'partially_completed'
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

export type AgentName = 'scout' | 'echo' | 'sage'

export type AgentSource = {
  title: string
  url: string
  content: string
}

export type AgentExecuteRequest = {
  agent: AgentName
  message: string
  mode?: 'explain' | 'quiz' | 'summarize' | 'gaps' | 'revision_plan' | 'code'
  difficulty?: 'beginner' | 'intermediate' | 'deep' | 'auto'
}

export type AgentExecuteResponse = {
  agent: AgentName
  answer: string
  sources: AgentSource[]
  referenced_docs?: Array<{ id?: string; title?: string; source_type?: string }>
  suggested_study_tasks?: Array<{ title: string; duration_minutes: number; priority: string }>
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
  proposal_id: string | null
  plan: {
    week_start: string
    week_end: string
    scheduled_tasks: SunnyScheduledTask[]
    unscheduled_tasks: Array<{ id?: string; title: string; reason: string }>
    flagged_tasks?: Array<{ task_id?: string; task_title?: string; reason?: string }>
    requires_approval: boolean
    applied: boolean
    source_email?: string | null
    work_email_kind?: 'student' | 'organizational' | null
    filtered_personal_count?: number
    notification_deadlines_found?: number
    pip_audit?: {
      collaborators: string[]
      checked_existing_count: number
      new_blocks_count: number
      update_count: number
      duplicate_skipped_count: number
      manual_review_flagged: Array<{ task_id?: string; task_title?: string; reason?: string }>
      conflicts: Array<{ task_id?: string; task_title?: string; clashes_with?: string[] }>
    }
  }
  requires_approval: boolean
  applied: boolean
  nothing_to_schedule?: boolean
  polite_message?: string | null
  notification_deadlines_found?: number
  source_email?: string | null
  work_email_kind?: 'student' | 'organizational' | null
  filtered_personal_count?: number
}

export type SunnyApprovalResponse = {
  proposal_id: string
  status: 'approved' | 'rejected'
  applied: boolean
  updated_tasks?: number
}

export type AgentRoleId = 'research' | 'planner' | 'task' | 'communication'

export type TaskChangeEntry = {
  timestamp: string
  action: string
  source: string
  summary: string
}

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
  updated_at?: string | null
  completed_at?: string | null
  manual_edited?: boolean
  change_history?: TaskChangeEntry[]
  needs_review_reason?: string | null
}

export type BackendRoutine = {
  id: string
  title: string
  days: string[]
  start_time: string
  end_time: string
}

export type MemoryCategory = 'Preferences' | 'People' | 'Goals' | 'Routines'
export type MemoryBucket = 'profile' | 'knowledge' | 'experience' | 'conversation'
export type MemorySourceType =
  | 'user_explicit'
  | 'uploaded_doc'
  | 'task_outcome'
  | 'conversation_summary'
  | 'ai_inferred'
export type MemoryConfidence = 'confirmed' | 'inferred'
export type MemoryAgentId = 'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'

export type BackendMemory = {
  id: string
  category: MemoryCategory
  memory_category?: MemoryBucket
  title?: string | null
  text: string
  source_type?: MemorySourceType
  source_label?: string | null
  confidence?: MemoryConfidence
  agent_access?: MemoryAgentId[]
  created_at: string
  updated_at?: string | null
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

export type PrimaryFocus = 'studies' | 'professional' | 'personal' | 'multiple'
export type OnboardingStatus = 'not_started' | 'in_progress' | 'completed' | 'skipped'

export type AgentPreferences = {
  moki: {
    main_goals: string[]
    responsibilities: string[]
    interaction_style: 'concise' | 'conversational' | 'structured'
    proactive_suggestions: boolean
  }
  scout: {
    research_interests: string[]
    research_depth: 'concise' | 'balanced' | 'deep'
    source_quality: 'broad' | 'authoritative_only' | 'academic_and_official'
  }
  sunny: {
    work_start: string
    work_end: string
    schedule_style: 'balanced' | 'deep_work_blocks' | 'light_buffers'
    protected_routine_notes: string[]
  }
  pip: {
    task_categories: string[]
    priority_bias: 'deadline_driven' | 'balanced' | 'impact_first'
    reminder_style: 'standard' | 'early_warnings' | 'minimal'
  }
  echo: {
    tone: 'warm' | 'professional' | 'casual' | 'executive'
    response_length: 'concise' | 'balanced' | 'detailed'
    formality: 'casual' | 'neutral' | 'formal'
  }
}

export type IntegrationPermissions = {
  proactive_suggestions_approved: boolean
  academic_calendar_interest: boolean
  gmail_notifications_interest: boolean
  google_calendar_interest: boolean
  external_data_access_active: boolean
  work_email?: string | null
  work_email_kind?: 'student' | 'organizational' | null
  work_email_verified_at?: string | null
}

export type UserProfileRecord = {
  user_id: string
  display_name?: string | null
  primary_focus?: PrimaryFocus | null
  role_or_context?: string | null
  onboarding_status: OnboardingStatus
  onboarding_state: {
    current_question_id?: string | null
    answered_questions: string[]
    skipped_questions: string[]
    history_stack: string[]
    last_actions: string[]
  }
  agent_preferences: AgentPreferences
  integration_permissions: IntegrationPermissions
  created_at: string
  updated_at: string
  completed_at?: string | null
}

export type QuestionOption = {
  id: string
  label: string
  description?: string | null
}

export type QuestionDefinition = {
  question_id: string
  question_text: string
  moki_prompt: string
  answer_type: 'single_select' | 'multi_select' | 'short_text' | 'time_window'
  available_options: QuestionOption[]
  required: boolean
  skip_allowed: boolean
  allow_free_text: boolean
  placeholder?: string | null
}

export type OnboardingProgress = {
  answered_count: number
  estimated_total: number
  percent: number
  can_go_back: boolean
}

export type OnboardingStepResponse = {
  profile: UserProfileRecord
  current_question: QuestionDefinition | null
  progress: OnboardingProgress
  applied_actions: string[]
}

export type UpdateProfileRequest = {
  display_name?: string | null
  primary_focus?: PrimaryFocus | null
  role_or_context?: string | null
  agent_preferences?: AgentPreferences
  integration_permissions?: IntegrationPermissions
}

export type RunSummaryRecord = {
  run_id: string
  message: string
  status: RunStatus
  created_at: string
  updated_at: string
  last_seq: number
  current_proposal_id?: string | null
  approved_proposal_id?: string | null
  approval_decision?: ApprovalDecision | null
  events: RunEvent[]
}

export type RunListResponse = {
  runs: RunSummaryRecord[]
}

export type RunDetailResponse = {
  run: RunSummaryRecord
  events: RunEvent[]
}

export type FocusSessionRecord = {
  id: string
  user_id: string
  task_id?: string | null
  task_title?: string | null
  target_minutes: number
  elapsed_minutes: number
  status: 'active' | 'completed' | 'abandoned'
  coins_awarded: number
  xp_awarded: number
  started_at: string
  ended_at?: string | null
}

export type CatalogItemRecord = {
  id: string
  kind: 'theme' | 'hat' | 'outfit' | 'accessory'
  name: string
  description: string
  price: number
  preview_color: string
  owned: boolean
}

export type UserProgressionRecord = {
  user_id: string
  moki_coins: number
  xp: number
  current_streak: number
  longest_streak: number
  streak_shields: number
  last_active_date?: string | null
  spin_tickets: number
  total_focus_minutes: number
  completed_sessions_count: number
  sage_unlocked: boolean
  active_theme: string
  equipped_hat?: string | null
  equipped_outfit?: string | null
  equipped_accessory?: string | null
  owned_items: string[]
  referral_code: string
  referred_by_code?: string | null
  referral_activated: boolean
  daily_target_sessions: number
  daily_target_tasks: number
  daily_target_claimed_date?: string | null
}

export type ReferralEventRecord = {
  id: string
  referrer_user_id: string
  referred_user_id: string
  referral_code: string
  reward_theme_id?: string | null
  referrer_coins: number
  referred_coins: number
  status: 'pending' | 'claimed'
  created_at: string
  claimed_at?: string | null
}

export type ProgressionStateResponse = {
  progression: UserProgressionRecord
  active_session: FocusSessionRecord | null
  recent_sessions: FocusSessionRecord[]
  catalog: CatalogItemRecord[]
  sage_requirement: {
    coins: number
    streak: number
    eligible: boolean
  }
  today_progress: {
    date: string
    tasks_completed_today: number
    sessions_completed_today: number
    target_tasks: number
    target_sessions: number
    claimed_today: boolean
    eligible_to_claim: boolean
  }
  weekly_challenge?: {
    week_key: string
    sessions_completed: number
    target_sessions: number
    minutes_focused: number
    target_minutes: number
    coins_reward: number
    xp_reward: number
    claimed_this_week: boolean
    eligible_to_claim: boolean
  }
  milestones?: Array<{
    id: string
    title: string
    target: number
    progress: number
    unlocked: boolean
  }>
  reward_history?: Array<{
    id: string
    event_type: string
    coins_delta: number
    xp_delta: number
    shields_delta: number
    description: string
    created_at: string
  }>
  referrals: ReferralEventRecord[]
  incoming_referral: ReferralEventRecord | null
}

export type SpinPrizeResponse = {
  prize_id: string
  label: string
  value: number
  progression: UserProgressionRecord
}
