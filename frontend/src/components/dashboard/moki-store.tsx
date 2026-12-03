'use client'

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { initialTasks, type AgentId, type Priority, type Task } from '@/lib/moki-data'
import { createRun, streamRunEvents, WorkflowApiError, WorkflowConfigError } from '@/workflow/client'
import type { RunEvent, RunStatus } from '@/workflow/types'

export type View = 'overview' | 'chat' | 'tasks' | 'schedule' | 'agents' | 'memory' | 'activity'

export type ChatMessage = {
  id: string
  role: 'user' | 'moki'
  text: string
  bullets?: string[]
  agents?: AgentId[]
  runId?: string
  runStatus?: RunStatus
  events?: RunEvent[]
  error?: string
  isSyntheticPreview?: boolean
}

type MokiState = {
  view: View
  setView: (v: View) => void
  tasks: Task[]
  toggleTask: (id: string) => void
  addTask: (input: { title: string; priority: Priority; due: string; agent: AgentId }) => void
  removeTask: (id: string) => void
  messages: ChatMessage[]
  thinking: AgentId[] | null
  sendMessage: (text: string) => void
  clearChat: () => void
}

const MokiContext = createContext<MokiState | null>(null)

const DEFAULT_THINKING_AGENTS: AgentId[] = ['planner', 'task']

function formatWorkflowError(err: unknown): string {
  if (err instanceof WorkflowConfigError) {
    return err.message
  }
  if (err instanceof WorkflowApiError) {
    return err.code && err.code !== 'http_error' ? `${err.message} (${err.code})` : err.message
  }
  if (err instanceof Error && err.message) {
    return err.message
  }
  return 'Something went wrong while communicating with the MOKI workflow API.'
}

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException
    ? err.name === 'AbortError'
    : err instanceof Error && err.name === 'AbortError'
}

function applyEventToMessage(message: ChatMessage, event: RunEvent): ChatMessage {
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

  switch (event.type) {
    case 'change_understood': {
      if (nextStatus === 'queued') {
        nextStatus = 'running'
      }
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      } else if (!nextText || nextText === 'Starting workflow run…') {
        nextText = 'Understood your scheduling request.'
      }
      break
    }
    case 'conflict_found': {
      if (nextStatus === 'queued') {
        nextStatus = 'running'
      }
      if (!nextText || nextText === 'Starting workflow run…') {
        nextText = 'Identified a conflict in the schedule.'
      }
      break
    }
    case 'proposal_ready': {
      // proposal_ready means awaiting approval — never mark the run completed here.
      nextStatus = 'awaiting_approval'
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      } else if (!nextText || nextText === 'Starting workflow run…') {
        nextText = 'Prepared a schedule proposal awaiting your approval.'
      }
      break
    }
    case 'plan_saved': {
      nextStatus = 'completed'
      if (typeof event.data.summary === 'string' && event.data.summary.trim()) {
        nextText = event.data.summary.trim()
      }
      break
    }
    case 'run_failed': {
      nextStatus = 'failed'
      nextError =
        typeof event.data.reason === 'string' && event.data.reason.trim()
          ? event.data.reason.trim()
          : 'The workflow run failed.'
      break
    }
  }

  return {
    ...message,
    agents: message.agents ?? DEFAULT_THINKING_AGENTS,
    runStatus: nextStatus,
    events: nextEvents,
    text: nextText,
    error: nextError,
    isSyntheticPreview,
  }
}

export function MokiProvider({ children }: { children: React.ReactNode }) {
  const [view, setViewState] = useState<View>('overview')
  const [tasks, setTasks] = useState<Task[]>(initialTasks)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [thinking, setThinking] = useState<AgentId[] | null>(null)

  const idRef = useRef(0)
  const activeStreamRef = useRef<AbortController | null>(null)
  const creatingRunRef = useRef(false)

  const nextId = () => `id-${++idRef.current}`

  useEffect(() => {
    return () => {
      activeStreamRef.current?.abort()
      activeStreamRef.current = null
    }
  }, [])

  const setView = useCallback((v: View) => {
    setViewState(v)
    if (typeof window !== 'undefined') window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [])

  const toggleTask = useCallback((id: string) => {
    setTasks((prev) => prev.map((t) => (t.id === id ? { ...t, done: !t.done } : t)))
  }, [])

  const addTask: MokiState['addTask'] = useCallback((input) => {
    setTasks((prev) => [{ id: `t-${Date.now()}`, done: false, ...input }, ...prev])
  }, [])

  const removeTask = useCallback((id: string) => {
    setTasks((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const clearChat = useCallback(() => {
    if (activeStreamRef.current) {
      activeStreamRef.current.abort()
      activeStreamRef.current = null
    }
    creatingRunRef.current = false
    setThinking(null)
    setMessages([])
  }, [])

  const sendMessage = useCallback((text: string) => {
    const trimmed = text.trim()
    if (!trimmed || creatingRunRef.current) return

    if (activeStreamRef.current) {
      activeStreamRef.current.abort()
      activeStreamRef.current = null
    }

    const controller = new AbortController()
    activeStreamRef.current = controller
    creatingRunRef.current = true

    const userMsgId = nextId()
    const mokiMsgId = nextId()

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', text: trimmed },
      {
        id: mokiMsgId,
        role: 'moki',
        text: 'Starting workflow run…',
        agents: DEFAULT_THINKING_AGENTS,
        runStatus: 'queued',
        events: [],
      },
    ])
    setThinking(DEFAULT_THINKING_AGENTS)

    const updateMokiMessage = (updater: (msg: ChatMessage) => ChatMessage) => {
      setMessages((prev) => prev.map((m) => (m.id === mokiMsgId ? updater(m) : m)))
    }

    void (async () => {
      let runId: string | null = null
      try {
        const created = await createRun(trimmed, { signal: controller.signal })
        creatingRunRef.current = false

        if (controller.signal.aborted) {
          return
        }

        runId = created.run_id
        updateMokiMessage((m) => ({
          ...m,
          runId: created.run_id,
          runStatus: created.status,
        }))

        await streamRunEvents(created.run_id, {
          signal: controller.signal,
          onEvent: (event) => {
            if (controller.signal.aborted) {
              return
            }
            updateMokiMessage((m) => applyEventToMessage(m, event))

            if (
              event.type === 'proposal_ready' ||
              event.type === 'plan_saved' ||
              event.type === 'run_failed'
            ) {
              if (activeStreamRef.current === controller) {
                setThinking(null)
              }
            }
          },
        })

        if (!controller.signal.aborted && activeStreamRef.current === controller) {
          setThinking(null)
          activeStreamRef.current = null
        }
      } catch (err) {
        creatingRunRef.current = false
        if (controller.signal.aborted || isAbortError(err)) {
          return
        }

        const errorMessage = formatWorkflowError(err)
        updateMokiMessage((m) => ({
          ...m,
          runId: m.runId ?? runId ?? undefined,
          runStatus: m.runStatus === 'awaiting_approval' || m.runStatus === 'completed' ? m.runStatus : 'failed',
          error: errorMessage,
        }))

        if (activeStreamRef.current === controller) {
          setThinking(null)
          activeStreamRef.current = null
        }
      }
    })()
  }, [])

  const value = useMemo(
    () => ({ view, setView, tasks, toggleTask, addTask, removeTask, messages, thinking, sendMessage, clearChat }),
    [view, setView, tasks, toggleTask, addTask, removeTask, messages, thinking, sendMessage, clearChat],
  )

  return <MokiContext.Provider value={value}>{children}</MokiContext.Provider>
}

export function useMoki() {
  const ctx = useContext(MokiContext)
  if (!ctx) throw new Error('useMoki must be used inside MokiProvider')
  return ctx
}
