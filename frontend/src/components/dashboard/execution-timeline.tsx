'use client'

import { useState } from 'react'
import {
  CheckCircle2,
  ChevronDown,
  Clock,
  Info,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { agentById } from '@/lib/moki-data'
import { toFriendlyErrorMessage } from '@/lib/friendly-errors'
import { deriveExecutionTimeline, type SpecialistStepStatus } from '@/workflow/timeline'
import type { RunEvent, RunStatus } from '@/workflow/types'
import { AgentAvatar, AgentPill } from './shared'

const STEP_BADGE: Record<SpecialistStepStatus, { label: string; className: string }> = {
  pending: { label: 'Queued', className: 'bg-muted text-plum-soft' },
  running: { label: 'Working', className: 'bg-lavender/70 text-plum' },
  under_review: { label: 'Moki reviewing', className: 'bg-butter text-plum' },
  revision_requested: { label: 'Revising', className: 'bg-peach text-plum' },
  accepted: { label: 'Approved by Moki', className: 'bg-mint text-plum' },
  completed: { label: 'Completed (with notes)', className: 'bg-butter/80 text-plum' },
  failed: { label: 'Needs attention', className: 'bg-butter/75 text-plum' },
  cancelled: { label: 'Cancelled', className: 'bg-muted text-plum-soft' },
}

export function ExecutionTimeline({
  events,
  runStatus,
  onCancel,
}: {
  events?: RunEvent[]
  runStatus?: RunStatus
  onCancel?: () => void
}) {
  const timeline = deriveExecutionTimeline(events, runStatus)
  const isActive = runStatus === 'queued' || runStatus === 'running'
  const [expanded, setExpanded] = useState(false)

  if (!events || events.length === 0) return null

  const completedCount = timeline.tasks.filter(
    (t) => t.status === 'accepted' || t.status === 'completed',
  ).length
  const totalCount = timeline.tasks.length

  const headerSummary = isActive
    ? timeline.latestNarration || 'Moki is coordinating your request…'
    : totalCount > 0
      ? `${totalCount} specialist step${totalCount === 1 ? '' : 's'} · ${completedCount} completed${timeline.hasRevisions ? ' · revised' : ''}`
      : timeline.understoodSummary || 'Handled directly by Moki'

  const isOpen = isActive || expanded

  return (
    <div className="mt-3 rounded-2xl border border-border/80 bg-ivory/70">
      <div className="flex items-center justify-between gap-2 px-3.5 py-2.5">
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={isOpen}
          className="flex min-w-0 flex-1 items-center gap-2 text-left text-xs font-medium text-plum hover:text-plum/80"
        >
          <Sparkles
            className={cn(
              'size-3.5 shrink-0 text-[#8f78e8]',
              isActive && 'motion-safe:animate-pulse',
            )}
            aria-hidden="true"
          />
          <span className="truncate">{headerSummary}</span>
          <ChevronDown
            className={cn(
              'ml-auto size-4 shrink-0 text-plum-soft transition-transform duration-200',
              isOpen && 'rotate-180',
            )}
            aria-hidden="true"
          />
        </button>

        {isActive && onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="shrink-0 rounded-full border border-border bg-white px-2.5 py-1 text-[11px] font-medium text-plum-soft transition-colors hover:bg-peach/40 hover:text-plum"
          >
            Stop
          </button>
        )}
      </div>

      {isOpen && (
        <div className="border-t border-border/70 px-3.5 py-3">
          {timeline.goal && (
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
              <p className="font-medium text-plum">
                Goal: <span className="font-normal text-plum/85">{timeline.goal}</span>
              </p>
              {timeline.selectedAgents.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {timeline.selectedAgents.map((id) => (
                    <AgentPill key={id} id={id} />
                  ))}
                </div>
              )}
            </div>
          )}

          {timeline.contextSources && timeline.contextSources.length > 0 && (
            <div className="mb-3 flex flex-wrap items-center gap-1.5 text-[11px] text-plum-soft">
              <span className="font-medium text-plum">Context retrieved:</span>
              {timeline.contextSources.map((src, i) => (
                <span
                  key={`${src.source}-${i}`}
                  className="rounded-full border border-border bg-white px-2 py-0.5 font-rounded"
                >
                  {src.source.replace(/_/g, ' ')}
                  {typeof src.count === 'number' ? ` (${src.count})` : src.detail ? ` · ${src.detail}` : ''}
                </span>
              ))}
            </div>
          )}

          {timeline.tasks.length > 0 ? (
            <ol className="flex flex-col gap-2" aria-label="Execution steps">
              {timeline.tasks.map((step) => {
                const agent = agentById(step.roleId)
                const badge = STEP_BADGE[step.status]
                const stepActive =
                  step.status === 'running' ||
                  step.status === 'under_review' ||
                  step.status === 'revision_requested'

                return (
                  <li
                    key={step.taskId}
                    className="flex items-start gap-2.5 rounded-xl border border-border/60 bg-white px-3 py-2.5 text-xs text-plum"
                  >
                    <div className="relative mt-0.5 shrink-0">
                      <AgentAvatar id={step.roleId} size="sm" />
                      {stepActive && (
                        <span
                          aria-hidden="true"
                          className={cn(
                            'absolute -right-0.5 -top-0.5 size-2.5 rounded-full ring-2 ring-white motion-safe:animate-ping',
                            agent.dot,
                          )}
                        />
                      )}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="font-semibold text-plum">
                          {step.label}
                          {step.attemptNumber > 1 && (
                            <span className="ml-1.5 font-normal text-plum-soft">
                              · Attempt {step.attemptNumber}
                            </span>
                          )}
                        </span>
                        <span
                          className={cn(
                            'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium',
                            badge.className,
                          )}
                        >
                          {step.status === 'accepted' && (
                            <CheckCircle2 className="size-3 text-[#2f7d57]" aria-hidden="true" />
                          )}
                          {step.status === 'under_review' && (
                            <ShieldCheck className="size-3" aria-hidden="true" />
                          )}
                          {step.status === 'revision_requested' && (
                            <RefreshCw className="size-3" aria-hidden="true" />
                          )}
                          {step.status === 'failed' && (
                            <Info className="size-3 text-[#8a6318]" aria-hidden="true" />
                          )}
                          {step.status === 'cancelled' && (
                            <XCircle className="size-3" aria-hidden="true" />
                          )}
                          {step.status === 'pending' && (
                            <Clock className="size-3" aria-hidden="true" />
                          )}
                          {badge.label}
                        </span>
                      </div>

                      {step.instruction && (
                        <p className="mt-1 line-clamp-2 text-plum/80">{step.instruction}</p>
                      )}

                      {step.reviewSummary && (
                        <p className="mt-1 text-[11px] text-plum-soft">
                          Moki review: {step.reviewSummary}
                        </p>
                      )}

                      {step.issues && step.issues.length > 0 && (
                        <ul className="mt-1 list-disc pl-4 text-[11px] text-[#9a3412]">
                          {step.issues.map((issue, idx) => (
                            <li key={idx}>{issue}</li>
                          ))}
                        </ul>
                      )}

                      {step.error && (
                        <p className="mt-1 text-[11px] text-plum-soft">
                          {toFriendlyErrorMessage(step.error)}
                        </p>
                      )}
                    </div>
                  </li>
                )
              })}
            </ol>
          ) : (
            <p className="text-xs text-plum-soft">
              {timeline.understoodSummary || 'Answered directly by Moki without specialist delegation.'}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
