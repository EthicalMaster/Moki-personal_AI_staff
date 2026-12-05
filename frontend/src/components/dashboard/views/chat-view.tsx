'use client'

import Image from 'next/image'
import { useEffect, useRef } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  ExternalLink,
  Info,
  RotateCcw,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { agentById } from '@/lib/moki-data'
import { MokiMark } from '@/components/moki-logo'
import type { ProposedSlot, RunEvent, RunStatus } from '@/workflow/types'
import { getProposalIdFromEvents, useMoki } from '../moki-store'
import { AskMokiInput } from '../ask-moki-input'
import { AgentAvatar, AgentPill, PageHeader } from '../shared'

const STATUS_LABELS: Record<RunStatus, { label: string; className: string }> = {
  queued: { label: 'Queued', className: 'bg-muted text-plum-soft' },
  running: { label: 'Running', className: 'bg-lavender/60 text-plum' },
  awaiting_approval: { label: 'Awaiting approval', className: 'bg-butter text-plum' },
  completed: { label: 'Completed', className: 'bg-mint text-plum' },
  failed: { label: 'Failed', className: 'bg-peach text-plum' },
}

function formatProposedSlot(slot?: ProposedSlot): string | null {
  if (!slot) return null
  const day = typeof slot.day === 'string' ? slot.day.trim() : ''
  const start = typeof slot.start === 'string' ? slot.start.trim() : ''
  const duration = typeof slot.duration_minutes === 'number' ? `${slot.duration_minutes} min` : ''
  const timezone = typeof slot.timezone === 'string' ? slot.timezone.trim() : ''

  const dateTime = [day, start ? `at ${start}` : ''].filter(Boolean).join(' ')
  const meta = [duration, timezone].filter(Boolean).join(' · ')
  if (!dateTime && !meta) return null
  return meta ? `${dateTime || 'Proposed slot'} (${meta})` : dateTime
}

function RunEventItem({ event }: { event: RunEvent }) {
  const { seq, type, data } = event

  if (type === 'change_understood') {
    const summary = typeof data.summary === 'string' && data.summary.trim() ? data.summary : 'Schedule change understood.'
    return (
      <li className="flex gap-2.5 rounded-xl bg-ivory px-3.5 py-2.5 text-sm text-plum">
        <Sparkles className="mt-0.5 size-4 shrink-0 text-[#8f78e8]" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">Change understood</span>
            <span className="font-mono text-[11px] text-plum-soft">#{seq}</span>
          </div>
          <p className="mt-0.5 text-plum/90">{summary}</p>
        </div>
      </li>
    )
  }

  if (type === 'conflict_found') {
    const reason = typeof data.reason === 'string' && data.reason.trim() ? data.reason : 'Scheduling conflict detected.'
    const taskId = typeof data.task_id === 'string' && data.task_id.trim() ? data.task_id : null
    return (
      <li className="flex gap-2.5 rounded-xl border border-[#f5a68f]/60 bg-peach/35 px-3.5 py-2.5 text-sm text-plum">
        <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[#c2410c]" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">Conflict found{taskId ? ` (${taskId})` : ''}</span>
            <span className="font-mono text-[11px] text-plum-soft">#{seq}</span>
          </div>
          <p className="mt-0.5 text-plum/90">{reason}</p>
        </div>
      </li>
    )
  }

  if (type === 'proposal_ready') {
    const slotText = formatProposedSlot(data.proposed_slot)
    const taskId = typeof data.task_id === 'string' && data.task_id.trim() ? data.task_id : null
    return (
      <li className="flex gap-2.5 rounded-xl border border-lavender-deep/60 bg-lavender/40 px-3.5 py-2.5 text-sm text-plum">
        <CalendarClock className="mt-0.5 size-4 shrink-0 text-plum" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">Proposal ready — awaiting approval</span>
            <span className="font-mono text-[11px] text-plum-soft">#{seq}</span>
          </div>
          {slotText && (
            <p className="mt-1 font-medium text-plum">
              Proposed time{taskId ? ` for ${taskId}` : ''}: {slotText}
            </p>
          )}
          <p className="mt-0.5 text-xs text-plum-soft">
            Awaiting your approval — no calendar changes have been applied.
          </p>
        </div>
      </li>
    )
  }

  if (type === 'plan_saved') {
    const summary = typeof data.summary === 'string' && data.summary.trim() ? data.summary : 'Plan saved.'
    return (
      <li className="flex gap-2.5 rounded-xl bg-mint/45 px-3.5 py-2.5 text-sm text-plum">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[#2f7d57]" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">Plan saved</span>
            <span className="font-mono text-[11px] text-plum-soft">#{seq}</span>
          </div>
          <p className="mt-0.5 text-plum/90">{summary}</p>
        </div>
      </li>
    )
  }
  if (type === 'needs_clarification') {
    const question =
      typeof data.question === 'string' && data.question.trim()
        ? data.question
        : 'I need a little more information to schedule this task.'

    return (
      <li className="flex gap-2.5 rounded-xl border border-lavender-deep/60 bg-lavender/40 px-3.5 py-2.5 text-sm text-plum">
        <Info className="mt-0.5 size-4 shrink-0 text-plum" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">One quick question</span>
            <span className="font-mono text-[11px] text-plum-soft">#{seq}</span>
          </div>
          <p className="mt-0.5 text-plum/90">{question}</p>
        </div>
      </li>
    )
  }
  const reason = typeof data.reason === 'string' && data.reason.trim() ? data.reason : 'Run execution failed.'
  return (
    <li className="flex gap-2.5 rounded-xl border border-destructive/30 bg-peach/40 px-3.5 py-2.5 text-sm text-plum">
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-2">
          <span className="font-medium">Run failed</span>
          <span className="font-mono text-[11px] text-plum-soft">#{seq}</span>
        </div>
        <p className="mt-0.5 text-plum/90">{reason}</p>
      </div>
    </li>
  )
}

function safeExternalHref(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl)
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString()
    }
    return null
  } catch {
    return null
  }
}

export function ChatView() {
  const { messages, thinking, sendMessage, submitApproval, clearChat } = useMoki()
  const endRef = useRef<HTMLDivElement>(null)
  const empty = messages.length === 0 && !thinking

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, thinking])

  return (
    <div className="flex min-h-[calc(100dvh-8rem)] flex-col">
      <PageHeader
        eyebrow="Ask Moki"
        title="What’s on your mind?"
        action={
          !empty && (
            <button
              type="button"
              onClick={clearChat}
              className="inline-flex items-center gap-2 self-start rounded-full border border-border bg-white px-4 py-2 text-sm font-medium text-plum hover:bg-muted"
            >
              <RotateCcw className="size-4" aria-hidden="true" /> New chat
            </button>
          )
        }
      />

      <div className="flex-1" aria-live="polite">
        {empty ? (
          <div className="flex flex-col items-center py-6 text-center">
            <div className="relative size-48 overflow-hidden rounded-full bg-[#f7f1e5]">
              <Image src="/images/moki-mascot.png" alt="Moki mascot waving hello" fill sizes="192px" className="scale-[1.9] object-cover" />
            </div>
            <h2 className="mt-6 font-serif text-3xl text-plum">Hi, I&apos;m Moki.</h2>
            <p className="mt-2 max-w-md text-plum-soft">
              Tell me what you need and I&apos;ll bring in the right specialist. Try one of the ideas below to see the crew in action.
            </p>
          </div>
        ) : (
          <ol className="flex flex-col gap-5">
            {messages.map((m) => {
              if (m.role === 'user') {
                return (
                  <li key={m.id} className="flex animate-pop-in justify-end">
                    <p className="max-w-[85%] rounded-[1.5rem] rounded-br-md bg-plum px-5 py-3 text-ivory sm:max-w-[70%]">{m.text}</p>
                  </li>
                )
              }

              const orderedEvents = [...(m.events ?? [])].sort((a, b) => a.seq - b.seq)
              const statusBadge = m.runStatus ? STATUS_LABELS[m.runStatus] : null
              const showBodyText = Boolean(m.text) && !(m.error && orderedEvents.length === 0 && m.text === 'Starting workflow run…')
              const hasRunFailedEvent = orderedEvents.some((evt) => evt.type === 'run_failed')
              const showTopLevelError = Boolean(m.error) && !hasRunFailedEvent
              const proposalId = m.sunnyProposalId ?? getProposalIdFromEvents(orderedEvents)
              const hasProposal = Boolean(proposalId)
              const isAwaitingApproval = m.runStatus === 'awaiting_approval'
              const canSubmitApproval = isAwaitingApproval && hasProposal && !m.approvalSubmitting && !m.approvalDecision
              const showApprovalBlock = isAwaitingApproval || Boolean(m.approvalDecision)

              return (
                <li key={m.id} className="flex animate-pop-in gap-3">
                  <MokiMark className="mt-1 size-9 shrink-0" />
                  <div className="max-w-[90%] rounded-[1.5rem] rounded-tl-md border border-border bg-white px-5 py-4 shadow-soft sm:max-w-[75%]">
                    {(m.agents || statusBadge || m.runId) && (
                      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                        {m.agents && (
                          <div className="flex flex-wrap gap-1.5">
                            {m.agents.map((a) => (
                              <AgentPill key={a} id={a} />
                            ))}
                          </div>
                        )}
                        <div className="flex flex-wrap items-center gap-1.5">
                          {statusBadge && (
                            <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${statusBadge.className}`}>
                              {statusBadge.label}
                            </span>
                          )}
                          {m.runId && (
                            <span className="font-mono text-[11px] text-plum-soft">{m.runId}</span>
                          )}
                        </div>
                      </div>
                    )}

                    {m.isSyntheticPreview && (
                      <div
                        role="note"
                        className="mb-3 flex items-center gap-2 rounded-xl border border-[#e7c454] bg-butter/70 px-3 py-2 text-xs font-medium text-plum"
                      >
                        <Info className="size-4 shrink-0 text-plum" aria-hidden="true" />
                        <span>Synthetic preview — no calendar changes made</span>
                      </div>
                    )}

                    {showBodyText && <p className="whitespace-pre-wrap leading-relaxed text-plum">{m.text}</p>}

                    {orderedEvents.length > 0 && (
                      <ul className="mt-3 flex flex-col gap-2" aria-label="Workflow run events">
                        {orderedEvents.map((evt) => (
                          <RunEventItem key={`${evt.run_id}-${evt.seq}`} event={evt} />
                        ))}
                      </ul>
                    )}

                    {m.bullets && m.bullets.length > 0 && (
                      <ul className="mt-3 flex flex-col gap-2">
                        {m.bullets.map((b, idx) => (
                          <li key={`${idx}-${b}`} className="flex gap-2.5 rounded-xl bg-ivory px-3 py-2 text-sm text-plum">
                            <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-[#8f78e8]" aria-hidden="true" />
                            {b}
                          </li>
                        ))}
                      </ul>
                    )}

                    {m.sources && m.sources.length > 0 && (
                      <div className="mt-3">
                        <p className="mb-2 font-rounded text-xs font-medium uppercase tracking-wide text-plum-soft">
                          Sources ({m.sources.length})
                        </p>
                        <ul className="flex flex-col gap-2" aria-label="Research sources">
                          {m.sources.map((src, idx) => {
                            const href = safeExternalHref(src.url)
                            return (
                              <li key={`${idx}-${src.url}`} className="rounded-xl bg-ivory px-3.5 py-2.5 text-sm text-plum">
                                {href ? (
                                  <a
                                    href={href}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-center gap-1.5 font-medium text-plum underline decoration-[#8f78e8]/60 underline-offset-2 hover:text-[#6d54d4]"
                                  >
                                    <span>{src.title || href}</span>
                                    <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
                                  </a>
                                ) : (
                                  <span className="font-medium text-plum">{src.title || src.url}</span>
                                )}
                                {src.content && (
                                  <p className="mt-1 text-xs leading-relaxed text-plum-soft">{src.content}</p>
                                )}
                              </li>
                            )
                          })}
                        </ul>
                      </div>
                    )}

                    {showTopLevelError && (
                      <div
                        role="alert"
                        className="mt-3 flex items-start gap-2.5 rounded-xl border border-destructive/30 bg-peach/35 px-3.5 py-2.5 text-sm text-plum"
                      >
                        <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
                        <div>
                          <p className="font-medium text-plum">Request failed</p>
                          <p className="mt-0.5 text-plum/90">{m.error}</p>
                        </div>
                      </div>
                    )}

                    {showApprovalBlock && (
                      <div className="mt-4 flex flex-col gap-1.5">
                        {m.approvalDecision ? (
                          <div className="flex items-center gap-2">
                            {m.approvalDecision === 'approve' ? (
                              <span className="inline-flex items-center gap-1.5 rounded-full bg-mint px-3 py-1 text-xs font-medium text-plum">
                                <CheckCircle2 className="size-3.5 text-[#2f7d57]" aria-hidden="true" />
                                Approved
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1.5 rounded-full bg-peach px-3 py-1 text-xs font-medium text-plum">
                                <XCircle className="size-3.5 text-[#c2410c]" aria-hidden="true" />
                                Rejected
                              </span>
                            )}
                          </div>
                        ) : (
                          <>
                            <div className="flex flex-wrap items-center gap-2">
                              <button
                                type="button"
                                disabled={!canSubmitApproval}
                                aria-disabled={!canSubmitApproval}
                                onClick={() => submitApproval(m.id, 'approve')}
                                className={
                                  canSubmitApproval
                                    ? 'rounded-full bg-mint px-3.5 py-1.5 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5'
                                    : 'cursor-not-allowed rounded-full bg-mint/60 px-3 py-1.5 text-xs font-medium text-plum/60'
                                }
                              >
                                {m.approvalSubmitting ? 'Submitting…' : 'Looks good'}
                              </button>
                              <button
                                type="button"
                                disabled={!canSubmitApproval}
                                aria-disabled={!canSubmitApproval}
                                onClick={() => submitApproval(m.id, 'reject')}
                                className={
                                  canSubmitApproval
                                    ? 'rounded-full bg-peach/80 px-3.5 py-1.5 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5'
                                    : 'cursor-not-allowed rounded-full bg-muted/70 px-3 py-1.5 text-xs font-medium text-plum/60'
                                }
                              >
                                {m.approvalSubmitting ? 'Submitting…' : 'Reject'}
                              </button>
                            </div>
                            {!hasProposal && (
                              <p className="text-xs text-plum-soft">
                                Approval is unavailable because no valid proposal ID was provided.
                              </p>
                            )}
                          </>
                        )}
                      </div>
                    )}
                  </div>
                </li>
              )
            })}
            {thinking && (
              <li className="flex animate-pop-in gap-3">
                <MokiMark className="mt-1 size-9 shrink-0" />
                <div className="flex items-center gap-3 rounded-[1.5rem] rounded-tl-md border border-border bg-white px-5 py-3 shadow-soft">
                  <div className="flex -space-x-2">
                    {thinking.map((a) => (
                      <AgentAvatar key={a} id={a} size="sm" className="ring-2 ring-white" />
                    ))}
                  </div>
                  <span className="text-sm text-plum-soft">
                    {thinking.map((a) => agentById(a).nickname).join(' & ')} {thinking.length > 1 ? 'are' : 'is'} on it
                  </span>
                  <span className="flex gap-1" aria-hidden="true">
                    {[0, 150, 300].map((d) => (
                      <span key={d} className="size-1.5 animate-bounce rounded-full bg-plum/40" style={{ animationDelay: `${d}ms` }} />
                    ))}
                  </span>
                </div>
              </li>
            )}
          </ol>
        )}
        <div ref={endRef} />
      </div>

      <div className="sticky bottom-4 mt-8">
        <AskMokiInput onSend={sendMessage} disabled={!!thinking} showSuggestions={empty} autoFocus />
      </div>
    </div>
  )
}
