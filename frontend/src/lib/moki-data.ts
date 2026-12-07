import type { LucideIcon } from 'lucide-react'
import { CalendarHeart, ListChecks, MessageCircleHeart, Telescope } from 'lucide-react'

export type AgentId = 'research' | 'planner' | 'task' | 'communication'

export type Agent = {
  id: AgentId
  name: string
  nickname: string
  role: string
  personality: string
  description: string
  icon: LucideIcon
  image: string
  bg: string
  softBg: string
  ring: string
  dot: string
  skills: string[]
}

export const agents: Agent[] = [
  {
    id: 'research',
    name: 'Research Agent',
    nickname: 'Scout',
    role: 'The curious one',
    personality: 'Endlessly curious, cites every source, never skims.',
    description:
      'Searches the live web via Tavily and hands you a concise brief with verified source links.',
    icon: Telescope,
    image: '/images/agent-research.png',
    bg: 'bg-lavender',
    softBg: 'bg-lavender/40',
    ring: 'ring-lavender-deep',
    dot: 'bg-[#8f78e8]',
    skills: ['Web research', 'Summaries', 'Comparisons', 'Cited briefs'],
  },
  {
    id: 'planner',
    name: 'Planner Agent',
    nickname: 'Sunny',
    role: 'The calm strategist',
    personality: 'Unflappable, protects your focus time like a bodyguard.',
    description:
      'Turns flexible tasks and protected routines into a realistic weekly plan awaiting your approval.',
    icon: CalendarHeart,
    image: '/images/agent-planner.png',
    bg: 'bg-butter',
    softBg: 'bg-butter/50',
    ring: 'ring-[#f2cf63]',
    dot: 'bg-[#e0a91f]',
    skills: ['Weekly plans', 'Time blocking', 'Deadlines', 'Routines'],
  },
  {
    id: 'task',
    name: 'Task Agent',
    nickname: 'Pip',
    role: 'The tidy finisher',
    personality: 'Loves a crossed-off list a little too much.',
    description:
      'Schedules fixed and flexible tasks, detects calendar clashes, and asks before applying changes.',
    icon: ListChecks,
    image: '/images/agent-task.png',
    bg: 'bg-mint',
    softBg: 'bg-mint/50',
    ring: 'ring-[#93d1b0]',
    dot: 'bg-[#3fa172]',
    skills: ['Scheduling', 'Clash detection', 'Priorities', 'Follow-ups'],
  },
  {
    id: 'communication',
    name: 'Communication Agent',
    nickname: 'Echo',
    role: 'The warm wordsmith',
    personality: 'Polite, punchy and never sends a reply-all by accident.',
    description:
      'Drafts emails, rewrites text, summarises long notes, and adjusts tone in your voice.',
    icon: MessageCircleHeart,
    image: '/images/agent-communication.png',
    bg: 'bg-peach',
    softBg: 'bg-peach/50',
    ring: 'ring-[#f5a68f]',
    dot: 'bg-[#e0704f]',
    skills: ['Email drafts', 'Rewriting', 'Summaries', 'Tone matching'],
  },
]

export const agentById = (id: AgentId) => agents.find((a) => a.id === id)!

export type Priority = 'high' | 'medium' | 'low'

export type Task = {
  id: string
  title: string
  note?: string
  priority: Priority
  due: string
  agent: AgentId
  done: boolean
  start?: string | null
  end?: string | null
  durationMinutes?: number | null
  deadline?: string | null
  taskType?: 'fixed' | 'flexible'
  completedAt?: string | null
  manualEdited?: boolean
  needsReviewReason?: string | null
}

export type ScheduleEvent = {
  id: string
  time: string
  end: string
  title: string
  place: string
  tone: 'lavender' | 'butter' | 'mint' | 'peach' | 'blush'
}

export type Routine = {
  id: string
  title: string
  days: string[]
  start_time: string
  end_time: string
}

export type Memory = {
  id: string
  category: 'Preferences' | 'People' | 'Goals' | 'Routines'
  bucket: 'profile' | 'knowledge' | 'experience' | 'conversation'
  title?: string | null
  text: string
  sourceType: 'user_explicit' | 'uploaded_doc' | 'task_outcome' | 'conversation_summary' | 'ai_inferred'
  sourceLabel?: string | null
  confidence: 'confirmed' | 'inferred'
  agentAccess: Array<'moki' | 'scout' | 'sunny' | 'pip' | 'echo' | 'sage'>
  learned: string
}

export type ActivityItem = {
  id: string
  agent: AgentId
  text: string
  time: string
  createdAt: string
}

export const suggestedPrompts = [
  'Research the best AI agent frameworks and email a summary to my team',
  'Help me organise my assignments this week',
  'Schedule a 1-hour project review tomorrow at 10 AM',
  'Draft a warm, concise weekly status update for my manager',
]
