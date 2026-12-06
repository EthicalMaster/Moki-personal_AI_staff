'use client'

import { useEffect, useState } from 'react'
import { ArrowLeft, Check, ChevronRight, RotateCcw, Sparkles, X } from 'lucide-react'
import { MokiCompanion, type MokiExpression } from '@/components/moki-companion'
import { agents } from '@/lib/moki-data'
import { cn } from '@/lib/utils'
import { useMoki } from './moki-store'

function parseCustomMultiText(raw: string): string[] {
  return raw
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
}

export function OnboardingFlow() {
  const {
    authUser,
    profile,
    onboardingStep,
    onboardingLoading,
    onboardingSubmitting,
    onboardingError,
    onboardingDismissedBanner,
    dismissOnboardingBanner,
    answerOnboarding,
    goBackOnboarding,
    skipOnboarding,
    resumeOnboarding,
    setProfileModalOpen,
    mokiCosmetics,
  } = useMoki()

  const [selectedOptions, setSelectedOptions] = useState<string[]>([])
  const [freeText, setFreeText] = useState('')
  const [justCompletedActions, setJustCompletedActions] = useState<string[] | null>(null)

  const currentQuestion = onboardingStep?.current_question ?? null
  const status = profile?.onboarding_status ?? 'not_started'

  useEffect(() => {
    setSelectedOptions([])
    setFreeText('')
  }, [currentQuestion?.question_id])

  if (onboardingLoading || !onboardingStep) {
    return null
  }

  if (justCompletedActions && status === 'completed') {
    return (
      <section
        aria-label="Moki setup complete"
        className="mb-6 overflow-hidden rounded-4xl border border-mint/70 bg-white shadow-lift"
      >
        <div className="grid items-center md:grid-cols-[210px_1fr]">
          <div className="flex flex-col items-center justify-center border-b border-border/60 bg-ivory/85 px-5 py-6 md:border-b-0 md:border-r">
            <MokiCompanion
              expression="celebrating"
              size="lg"
              customisationSlots={mokiCosmetics}
              label="Moki celebrating completed setup"
            />
            <span className="mt-2 rounded-full bg-mint px-3 py-0.5 font-rounded text-xs font-semibold text-plum">
              All set!
            </span>
          </div>

          <div className="p-6 sm:p-7">
            <div className="flex items-start justify-between gap-4">
              <div>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-mint px-3 py-1 font-rounded text-xs font-semibold text-plum">
                  <Check className="size-3.5" aria-hidden="true" />
                  Crew personalised
                </span>
                <h2 className="mt-2 font-serif text-2xl text-plum">
                  Ready when you are{profile?.display_name ? `, ${profile.display_name}` : ''}.
                </h2>
                <p className="mt-1 text-sm text-plum-soft">
                  Moki, Scout, Echo, Pip, and Sunny now tailor their work to your setup. You can adjust any
                  preference anytime from your profile.
                </p>
              </div>

              <button
                type="button"
                onClick={() => setJustCompletedActions(null)}
                aria-label="Dismiss setup summary"
                className="inline-flex size-9 shrink-0 items-center justify-center rounded-full border border-border text-plum-soft transition-colors hover:bg-ivory hover:text-plum"
              >
                <X className="size-4" />
              </button>
            </div>

            {justCompletedActions.length > 0 && (
              <div className="mt-4 rounded-2xl bg-ivory p-4">
                <p className="font-rounded text-xs uppercase tracking-wider text-plum-soft">Saved configuration</p>
                <ul className="mt-2 flex flex-wrap gap-2">
                  {justCompletedActions.map((action) => (
                    <li
                      key={action}
                      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-3 py-1 text-xs font-medium text-plum"
                    >
                      <Check className="size-3 text-emerald-700" aria-hidden="true" />
                      {action}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => setJustCompletedActions(null)}
                className="inline-flex items-center gap-2 rounded-full bg-plum px-5 py-2.5 text-sm font-medium text-ivory transition-transform hover:scale-[1.01]"
              >
                Continue to workspace
                <ChevronRight className="size-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setJustCompletedActions(null)
                  setProfileModalOpen(true)
                }}
                className="rounded-full border border-border bg-white px-4 py-2.5 text-sm font-medium text-plum transition-colors hover:bg-ivory"
              >
                Review profile &amp; preferences
              </button>
            </div>
          </div>
        </div>
      </section>
    )
  }

  if (status === 'skipped') {
    if (onboardingDismissedBanner) {
      return null
    }
    return (
      <section
        aria-label="Resume Moki setup"
        className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-lavender bg-white/95 px-5 py-3.5 shadow-soft"
      >
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex size-12 shrink-0 items-center justify-center rounded-2xl bg-ivory ring-1 ring-lavender">
            <MokiCompanion expression="idle" size="sm" className="scale-[0.5]" label="Moki waiting to resume setup" />
          </div>
          <div className="min-w-0">
            <p className="text-sm font-semibold text-plum">Personalised setup paused</p>
            <p className="text-xs text-plum-soft">
              Pick up where you left off so Moki and your agents remember your focus, hours, and tone.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={onboardingSubmitting}
            onClick={() => void resumeOnboarding()}
            className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-2 text-xs font-medium text-ivory transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            <RotateCcw className="size-3.5" aria-hidden="true" />
            Resume setup
          </button>
          <button
            type="button"
            onClick={dismissOnboardingBanner}
            aria-label="Dismiss setup reminder"
            className="inline-flex size-8 items-center justify-center rounded-full text-plum-soft transition-colors hover:bg-ivory hover:text-plum"
          >
            <X className="size-4" />
          </button>
        </div>
      </section>
    )
  }

  if ((status !== 'not_started' && status !== 'in_progress') || !currentQuestion) {
    return null
  }

  const firstName = profile?.display_name || authUser?.name?.split(' ')[0] || null
  const { progress, applied_actions: appliedActions } = onboardingStep

  const handleSubmitAnswer = async (payload: unknown) => {
    const res = await answerOnboarding(payload, currentQuestion.question_id)
    if (res && res.profile.onboarding_status === 'completed') {
      setJustCompletedActions(res.applied_actions ?? [])
    }
  }

  const toggleMultiOption = (optionId: string) => {
    setSelectedOptions((prev) => {
      if (optionId === 'keep_manual') {
        return prev.includes('keep_manual') ? [] : ['keep_manual']
      }
      const withoutManual = prev.filter((id) => id !== 'keep_manual')
      return withoutManual.includes(optionId)
        ? withoutManual.filter((id) => id !== optionId)
        : [...withoutManual, optionId]
    })
  }

  const toggleTextSuggestion = (label: string) => {
    const existing = parseCustomMultiText(freeText)
    const exists = existing.some((item) => item.toLowerCase() === label.toLowerCase())
    const next = exists
      ? existing.filter((item) => item.toLowerCase() !== label.toLowerCase())
      : [...existing, label]
    setFreeText(next.join(', '))
  }

  const handleContinueSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (onboardingSubmitting) return

    if (currentQuestion.answer_type === 'multi_select') {
      if (selectedOptions.length > 0) {
        await handleSubmitAnswer(selectedOptions)
        return
      }
      if (freeText.trim()) {
        await handleSubmitAnswer(freeText.trim())
      }
      return
    }

    if (freeText.trim()) {
      await handleSubmitAnswer(freeText.trim())
    }
  }

  const isMulti = currentQuestion.answer_type === 'multi_select'
  const isShortText = currentQuestion.answer_type === 'short_text'
  const isSingleOrWindow =
    currentQuestion.answer_type === 'single_select' || currentQuestion.answer_type === 'time_window'

  const canSubmitContinue = isMulti
    ? selectedOptions.length > 0 || freeText.trim().length > 0
    : freeText.trim().length > 0

  const companionExpression: MokiExpression = onboardingSubmitting
    ? 'writing'
    : onboardingError
      ? 'oops'
      : freeText.trim().length > 0 || selectedOptions.length > 0
        ? 'listening'
        : 'asking'

  const companionStateCopy =
    companionExpression === 'writing'
      ? 'Saving with your crew...'
      : companionExpression === 'oops'
        ? 'Needs a clearer answer'
        : companionExpression === 'listening'
          ? 'Listening closely...'
          : 'Moki is asking'

  const activeSpecialistIds =
    currentQuestion.question_id === 'study_planning' || currentQuestion.question_id === 'schedule_window'
      ? new Set(['planner', 'task'])
      : currentQuestion.question_id === 'communication_style'
        ? new Set(['communication'])
        : currentQuestion.question_id === 'study_context' || currentQuestion.question_id === 'work_role'
          ? new Set(['research', 'task'])
          : new Set(['research', 'planner', 'task', 'communication'])

  return (
    <section
      aria-label="Moki conversational onboarding"
      className="mb-7 overflow-hidden rounded-4xl border border-lavender bg-white shadow-lift"
    >
      <div className="border-b border-border/70 bg-ivory/80 px-6 py-4 sm:px-7">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1 rounded-full bg-lavender/70 px-2.5 py-0.5 font-rounded text-[11px] font-semibold text-plum">
                <Sparkles className="size-3" aria-hidden="true" />
                {firstName ? `Welcome, ${firstName}` : 'Meet Moki'}
              </span>
              <span className="font-rounded text-xs text-plum-soft">
                Your crew is listening &amp; adapting live
              </span>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {agents.map((agent) => {
                const Icon = agent.icon
                const highlighted = activeSpecialistIds.has(agent.id)
                return (
                  <span
                    key={agent.id}
                    className={cn(
                      'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-rounded text-[11px] transition-all',
                      highlighted
                        ? `${agent.bg} border-plum/20 font-medium text-plum shadow-xs`
                        : 'border-border/70 bg-white/70 text-plum-soft',
                    )}
                  >
                    <Icon className="size-3" aria-hidden="true" />
                    {agent.nickname}
                  </span>
                )
              })}
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="text-right">
              <p className="font-rounded text-xs font-medium text-plum">
                Step {Math.min(progress.answered_count + 1, progress.estimated_total)} of ~
                {progress.estimated_total}
              </p>
              <div className="mt-1 h-1.5 w-28 overflow-hidden rounded-full bg-lavender/50">
                <div
                  className="h-full rounded-full bg-plum transition-all duration-300"
                  style={{ width: `${Math.max(8, progress.percent)}%` }}
                />
              </div>
            </div>

            <button
              type="button"
              disabled={onboardingSubmitting}
              onClick={() => void skipOnboarding(true)}
              className="rounded-full border border-border bg-white px-3.5 py-1.5 text-xs font-medium text-plum-soft transition-colors hover:bg-ivory hover:text-plum disabled:opacity-50"
            >
              Finish later
            </button>
          </div>
        </div>
      </div>

      <div className="grid md:grid-cols-[220px_1fr]">
        <div className="flex flex-col items-center justify-center border-b border-border/60 bg-ivory/65 px-5 py-6 md:border-b-0 md:border-r">
          <MokiCompanion
            expression={companionExpression}
            size="lg"
            customisationSlots={mokiCosmetics}
            label={`Moki ${companionStateCopy.toLowerCase()}`}
          />
          <span className="mt-2 rounded-full border border-lavender bg-white px-3 py-1 font-rounded text-xs font-medium text-plum shadow-soft">
            {companionStateCopy}
          </span>
        </div>

        <div key={currentQuestion.question_id} className="animate-pop-in p-6 sm:p-7">
          {appliedActions.length > 0 && (
            <div className="mb-4 flex flex-wrap items-center gap-2">
              {appliedActions.slice(-2).map((act) => (
                <span
                  key={act}
                  className="inline-flex items-center gap-1 rounded-full bg-mint/55 px-3 py-1 text-xs font-medium text-plum"
                >
                  <Check className="size-3 text-emerald-800" aria-hidden="true" />
                  {act}
                </span>
              ))}
            </div>
          )}

          <p className="text-sm leading-relaxed text-plum-soft">{currentQuestion.moki_prompt}</p>
          <h2 className="mt-1.5 font-serif text-2xl leading-snug text-plum sm:text-[26px]">
            {currentQuestion.question_text}
          </h2>

        {currentQuestion.available_options.length > 0 && (
          <div className="mt-5 grid gap-2.5 sm:grid-cols-2">
            {currentQuestion.available_options.map((option) => {
              const selected = isMulti
                ? selectedOptions.includes(option.id)
                : isShortText
                  ? parseCustomMultiText(freeText).some(
                      (item) => item.toLowerCase() === option.label.toLowerCase(),
                    )
                  : false

              return (
                <button
                  key={option.id}
                  type="button"
                  disabled={onboardingSubmitting}
                  onClick={() => {
                    if (isSingleOrWindow) {
                      void handleSubmitAnswer(option.id)
                    } else if (isMulti) {
                      toggleMultiOption(option.id)
                    } else {
                      toggleTextSuggestion(option.label)
                    }
                  }}
                  className={cn(
                    'group flex items-start justify-between gap-3 rounded-2xl border px-4 py-3.5 text-left transition-all duration-150 disabled:opacity-50',
                    selected
                      ? 'border-plum bg-lavender/35 shadow-soft'
                      : 'border-border bg-ivory/60 hover:border-plum/40 hover:bg-white',
                  )}
                >
                  <div>
                    <p className="text-sm font-semibold text-plum">{option.label}</p>
                    {option.description && (
                      <p className="mt-0.5 text-xs text-plum-soft">{option.description}</p>
                    )}
                  </div>
                  <span
                    className={cn(
                      'mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border transition-colors',
                      selected
                        ? 'border-plum bg-plum text-ivory'
                        : 'border-border bg-white text-plum-soft group-hover:border-plum/40',
                    )}
                  >
                    {selected ? (
                      <Check className="size-3" aria-hidden="true" />
                    ) : isSingleOrWindow ? (
                      <ChevronRight className="size-3" aria-hidden="true" />
                    ) : null}
                  </span>
                </button>
              )
            })}
          </div>
        )}

        {(currentQuestion.allow_free_text || isMulti) && (
          <form onSubmit={(e) => void handleContinueSubmit(e)} className="mt-4">
            {currentQuestion.allow_free_text && (
              <div className="flex flex-col gap-2 sm:flex-row">
                <input
                  type="text"
                  value={freeText}
                  onChange={(e) => setFreeText(e.target.value)}
                  disabled={onboardingSubmitting}
                  placeholder={currentQuestion.placeholder || 'Or tell Moki in your own words...'}
                  className="w-full rounded-2xl border border-border bg-ivory/60 px-4 py-2.5 text-sm text-plum placeholder:text-plum-soft/65 focus:border-plum focus:bg-white focus:outline-none"
                />
                {(isShortText || isMulti || freeText.trim().length > 0) && (
                  <button
                    type="submit"
                    disabled={onboardingSubmitting || !canSubmitContinue}
                    className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-2xl bg-plum px-5 py-2.5 text-sm font-medium text-ivory transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    {onboardingSubmitting ? 'Saving...' : 'Continue'}
                    <ChevronRight className="size-4" aria-hidden="true" />
                  </button>
                )}
              </div>
            )}

            {!currentQuestion.allow_free_text && isMulti && (
              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={onboardingSubmitting || selectedOptions.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-2xl bg-plum px-5 py-2.5 text-sm font-medium text-ivory transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
                >
                  {onboardingSubmitting ? 'Saving...' : 'Continue'}
                  <ChevronRight className="size-4" aria-hidden="true" />
                </button>
              </div>
            )}
          </form>
        )}

        {onboardingError && (
          <p className="mt-3 rounded-2xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">
            {onboardingError}
          </p>
        )}

        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-border/70 pt-4">
          <button
            type="button"
            disabled={!progress.can_go_back || onboardingSubmitting}
            onClick={() => void goBackOnboarding()}
            className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium text-plum-soft transition-colors hover:bg-ivory hover:text-plum disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" />
            Previous question
          </button>

          {currentQuestion.skip_allowed && (
            <button
              type="button"
              disabled={onboardingSubmitting}
              onClick={() => void skipOnboarding(false)}
              className="rounded-full px-3.5 py-1.5 text-xs font-medium text-plum-soft transition-colors hover:bg-ivory hover:text-plum disabled:opacity-50"
            >
              Skip this question
            </button>
          )}
        </div>
        </div>
      </div>
    </section>
  )
}
