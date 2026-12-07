'use client'

import { useEffect, useRef } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Info,
  RotateCcw,
  XCircle,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { agentById } from '@/lib/moki-data'
import { toFriendlyErrorMessage } from '@/lib/friendly-errors'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiMark } from '@/components/moki-logo'
import { safeExternalHref } from '@/workflow/markdown'
import type { RunStatus } from '@/workflow/types'
import { getProposalIdFromEvents, useMoki } from '../moki-store'
import { AskMokiInput } from '../ask-moki-input'
import { ExecutionTimeline } from '../execution-timeline'
import { MarkdownContent } from '../markdown-content'
import { AgentAvatar, AgentPill, PageHeader } from '../shared'

const STATUS_LABELS: Record<RunStatus, { label: string; className: string }> = {
  queued: { label: 'Queued', className: 'bg-muted text-plum-soft' },
  running: { label: 'Running', className: 'bg-lavender/60 text-plum' },
  awaiting_approval: { label: 'Awaiting approval', className: 'bg-butter text-plum' },
  completed: { label: 'Completed', className: 'bg-mint text-plum' },
  failed: { label: 'Needs attention', className: 'bg-butter/75 text-plum' },
  cancelled: { label: 'Cancelled', className: 'bg-muted text-plum-soft' },
}

export function ChatView() {
  const {
    messages,
    thinking,
    sendMessage,
    cancelActiveRun,
    submitApproval,
    clearChat,
    mokiCosmetics,
  } = useMoki()
  const endRef = useRef<HTMLDivElement>(null)
  const empty = messages.length === 0 && thinking === null
  const isBusy = thinking !== null

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, thinking])

  return (
    <div className="flex min-h-[calc(100dvh-9rem)] flex-col">
      <PageHeader
        eyebrow="Ask Moki"
        title="What’s on your mind?"
        action={
          !empty && (
            <button
              type="button"
              onClick={clearChat}
              className="inline-flex items-center gap-2 self-start rounded-full border border-border bg-white px-4 py-2 text-sm font-medium text-plum transition-colors hover:bg-muted"
            >
              <RotateCcw className="size-4" aria-hidden="true" /> New chat
            </button>
          )
        }
      />

      <div className={cn('min-w-0 flex-1', empty ? 'flex flex-col justify-center py-4' : 'pb-8')} aria-live="polite">
        {empty ? (
          <div className="flex flex-col items-center py-2 text-center">
            <MokiCompanion expression="idle" size="lg" customisationSlots={mokiCosmetics} label="Moki ready to coordinate" />
            <h2 className="mt-4 font-serif text-3xl text-plum">Hi, I&apos;m Moki.</h2>
            <p className="mt-2 max-w-md text-pretty text-plum-soft">
              Tell me what you need in plain language — I&apos;ll plan the steps, bring in the right specialists, review their work, and give you one clear answer.
            </p>
          </div>
        ) : (
          <ol className="flex flex-col gap-5">
            {messages.map((m, idx) => {
              if (m.role === 'user') {
                return (
                  <li key={m.id} className="flex animate-pop-in justify-end">
                    <p className="max-w-[85%] break-words rounded-[1.5rem] rounded-br-md bg-plum px-5 py-3 text-[15px] leading-relaxed text-ivory sm:max-w-[70%]">
                      {m.text}
                    </p>
                  </li>
                )
              }

              const prevUserPrompt =
                idx > 0 && messages[idx - 1]?.role === 'user' ? messages[idx - 1].text : null
              const orderedEvents = [...(m.events ?? [])].sort((a, b) => a.seq - b.seq)
              const statusBadge = m.runStatus ? STATUS_LABELS[m.runStatus] : null
              const isRunActive = m.runStatus === 'queued' || m.runStatus === 'running'
              const showBodyText =
                Boolean(m.text) &&
                !(m.error && orderedEvents.length === 0 && (m.text === 'Starting workflow run…' || m.text === 'Understanding your request…'))
              const hasRunFailedEvent = orderedEvents.some((evt) => evt.type === 'run_failed')
              const showTopLevelError = Boolean(m.error) && (!hasRunFailedEvent || orderedEvents.length === 0)
              const proposalId = m.sunnyProposalId ?? getProposalIdFromEvents(orderedEvents)
              const hasProposal = Boolean(proposalId)
              const isAwaitingApproval = m.runStatus === 'awaiting_approval'
              const canSubmitApproval = isAwaitingApproval && hasProposal && !m.approvalSubmitting && !m.approvalDecision
              const showApprovalBlock = isAwaitingApproval || Boolean(m.approvalDecision)
              const hasStructuredSources = Boolean(m.sources && m.sources.length > 0)

              return (
                <li key={m.id} className="flex min-w-0 animate-pop-in gap-3">
                  <div className="relative mt-1 size-9 shrink-0">
                    <MokiMark
                      className={cn(
                        'size-9 transition-transform duration-300',
                        isRunActive && 'motion-safe:scale-105',
                      )}
                    />
                    {isRunActive && (
                      <span
                        aria-hidden="true"
                        className="pointer-events-none absolute -inset-1 rounded-full ring-2 ring-lavender-deep/70 motion-safe:animate-pulse"
                      />
                    )}
                  </div>

                  <div className="min-w-0 max-w-[min(92%,46rem)] flex-1 rounded-[1.5rem] rounded-tl-md border border-border bg-white px-5 py-4 shadow-soft">
                    {(m.agents || statusBadge || m.runId) && (
                      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                        {m.agents && m.agents.length > 0 ? (
                          <div className="flex flex-wrap gap-1.5">
                            {m.agents.map((a) => (
                              <AgentPill key={a} id={a} />
                            ))}
                          </div>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 rounded-full bg-lavender/45 px-2.5 py-1 font-rounded text-xs text-plum">
                            Moki
                          </span>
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

                    {showBodyText && (
                      <MarkdownContent
                        content={m.text}
                        stripSources={hasStructuredSources}
                      />
                    )}

                    {m.incompleteWarnings && m.incompleteWarnings.length > 0 && (
                      <div
                        role="note"
                        className="mt-3 flex items-start gap-2.5 rounded-xl border border-[#e7c454] bg-butter/45 px-3.5 py-2.5 text-xs text-plum"
                      >
                        <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[#b45309]" aria-hidden="true" />
                        <div>
                          <p className="font-semibold">Partial review notice</p>
                          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-plum/90">
                            {m.incompleteWarnings.map((warning, idx) => (
                              <li key={idx}>{warning}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                    )}

                    {orderedEvents.length > 0 && (
                      <ExecutionTimeline
                        events={orderedEvents}
                        runStatus={m.runStatus}
                        onCancel={
                          m.runId && isRunActive
                            ? () => void cancelActiveRun(m.runId!)
                            : undefined
                        }
                      />
                    )}

                    {m.bullets && m.bullets.length > 0 && (
                      <ul className="mt-3 flex flex-col gap-2">
                        {m.bullets.map((b, idx) => (
                          <li key={`${idx}-${b}`} className="flex gap-2.5 rounded-xl bg-ivory px-3 py-2 text-sm text-plum">
                            <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-[#8f78e8]" aria-hidden="true" />
                            <span className="min-w-0 break-words">{b}</span>
                          </li>
                        ))}
                      </ul>
                    )}

                    {m.sources && m.sources.length > 0 && (
                      <div className="mt-4 border-t border-border/70 pt-3">
                        <p className="mb-2 font-rounded text-xs font-medium uppercase tracking-wide text-plum-soft">
                          Sources ({m.sources.length})
                        </p>
                        <ul className="grid gap-2 sm:grid-cols-2" aria-label="Research sources">
                          {m.sources.map((src, idx) => {
                            const href = safeExternalHref(src.url)
                            return (
                              <li key={`${idx}-${src.url}`} className="min-w-0 rounded-xl border border-border/60 bg-ivory/70 px-3.5 py-2.5 text-sm text-plum">
                                {href ? (
                                  <a
                                    href={href}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex max-w-full items-center gap-1.5 font-medium text-plum underline decoration-[#8f78e8]/60 underline-offset-2 hover:text-[#5e44c7]"
                                  >
                                    <span className="truncate">{src.title || href}</span>
                                    <ExternalLink className="size-3.5 shrink-0" aria-hidden="true" />
                                  </a>
                                ) : (
                                  <span className="block truncate font-medium text-plum">{src.title || src.url}</span>
                                )}
                                {src.content && (
                                  <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-plum-soft">{src.content}</p>
                                )}
                              </li>
                            )
                          })}
                        </ul>
                      </div>
                    )}

                    {(showTopLevelError || (hasRunFailedEvent && m.runStatus === 'failed')) && (
                      <div
                        role="status"
                        className="mt-3 flex items-start gap-2.5 rounded-2xl border border-[#e7d4a8] bg-butter/35 px-4 py-3 text-sm text-plum"
                      >
                        <Info className="mt-0.5 size-4 shrink-0 text-[#8a6318]" aria-hidden="true" />
                        <div className="min-w-0 flex-1">
                          <p className="font-medium text-plum">Moki couldn&apos;t finish this step</p>
                          <p className="mt-0.5 break-words text-xs leading-relaxed text-plum-soft">
                            {toFriendlyErrorMessage(
                              m.error,
                              'Something interrupted that request. Try rephrasing or give it another try.',
                            )}
                          </p>
                          {prevUserPrompt && !isBusy && (
                            <button
                              type="button"
                              onClick={() => sendMessage(prevUserPrompt)}
                              className="mt-2.5 inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-3 py-1 text-xs font-semibold text-plum shadow-soft transition-colors hover:bg-muted"
                            >
                              <RotateCcw className="size-3" aria-hidden="true" /> Try again
                            </button>
                          )}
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
                                    ? 'rounded-full bg-mint px-4 py-1.5 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5'
                                    : 'cursor-not-allowed rounded-full bg-mint/60 px-4 py-1.5 text-xs font-medium text-plum/60'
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
                                    ? 'rounded-full bg-peach/80 px-4 py-1.5 text-xs font-semibold text-plum transition-transform hover:-translate-y-0.5'
                                    : 'cursor-not-allowed rounded-full bg-muted/70 px-4 py-1.5 text-xs font-medium text-plum/60'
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

            {thinking !== null && (
              <li className="flex animate-pop-in gap-3">
                <MokiMark className="mt-1 size-9 shrink-0" />
                <div className="flex items-center gap-3 rounded-[1.5rem] rounded-tl-md border border-border bg-white px-5 py-3 shadow-soft">
                  {thinking.length > 0 && (
                    <div className="flex -space-x-2">
                      {thinking.map((a) => (
                        <AgentAvatar key={a} id={a} size="sm" className="ring-2 ring-white" />
                      ))}
                    </div>
                  )}
                  <span className="text-sm text-plum-soft">
                    {thinking.length > 0
                      ? `${thinking.map((a) => agentById(a).nickname).join(' & ')} ${thinking.length > 1 ? 'are' : 'is'} working`
                      : 'Moki is planning & reviewing'}
                  </span>
                  <span className="flex gap-1" aria-hidden="true">
                    {[0, 150, 300].map((d) => (
                      <span
                        key={d}
                        className="size-1.5 rounded-full bg-plum/40 motion-safe:animate-pulse"
                        style={{ animationDelay: `${d}ms` }}
                      />
                    ))}
                  </span>
                </div>
              </li>
            )}
          </ol>
        )}
        <div ref={endRef} className="h-6" />
      </div>

      <div
        className={cn(
          'z-20 mt-4 bg-gradient-to-t from-ivory via-ivory/95 to-transparent pt-3',
          !empty && 'sticky bottom-3',
        )}
      >
        <AskMokiInput
          onSend={sendMessage}
          disabled={isBusy}
          showSuggestions={empty}
          autoFocus
        />
      </div>
    </div>
  )
}
