'use client'

import { useEffect, useState } from 'react'
import { Calendar, Check, Mail, RotateCcw, Save, ShieldCheck, X } from 'lucide-react'
import { MokiCompanion, type MokiExpression } from '@/components/moki-companion'
import type {
  AgentPreferences,
  IntegrationPermissions,
  PrimaryFocus,
} from '@/workflow/types'
import { useMoki } from './moki-store'

function listToCsv(items: string[] | undefined): string {
  return (items ?? []).join(', ')
}

function csvToList(raw: string): string[] {
  return raw
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
}

const DEFAULT_AGENT_PREFS: AgentPreferences = {
  moki: {
    main_goals: [],
    responsibilities: [],
    interaction_style: 'conversational',
    proactive_suggestions: true,
  },
  scout: {
    research_interests: [],
    research_depth: 'balanced',
    source_quality: 'broad',
  },
  sunny: {
    work_start: '09:00',
    work_end: '18:00',
    schedule_style: 'balanced',
    protected_routine_notes: [],
  },
  pip: {
    task_categories: [],
    priority_bias: 'balanced',
    reminder_style: 'standard',
  },
  echo: {
    tone: 'warm',
    response_length: 'balanced',
    formality: 'neutral',
  },
}

const DEFAULT_PERMS: IntegrationPermissions = {
  proactive_suggestions_approved: true,
  academic_calendar_interest: false,
  gmail_notifications_interest: false,
  google_calendar_interest: false,
  external_data_access_active: false,
}

export function ProfilePreferencesModal() {
  const {
    authUser,
    profile,
    profileLoading,
    profileError,
    profileModalOpen,
    setProfileModalOpen,
    saveProfileUpdates,
    restartOnboarding,
    resumeOnboarding,
    onboardingSubmitting,
    mokiCosmetics,
    setView,
  } = useMoki()

  const [displayName, setDisplayName] = useState('')
  const [primaryFocus, setPrimaryFocus] = useState<PrimaryFocus | ''>('')
  const [roleOrContext, setRoleOrContext] = useState('')
  const [prefs, setPrefs] = useState<AgentPreferences>(DEFAULT_AGENT_PREFS)
  const [perms, setPerms] = useState<IntegrationPermissions>(DEFAULT_PERMS)

  const [mokiGoalsText, setMokiGoalsText] = useState('')
  const [mokiRespText, setMokiRespText] = useState('')
  const [scoutInterestsText, setScoutInterestsText] = useState('')
  const [pipCategoriesText, setPipCategoriesText] = useState('')

  const [saving, setSaving] = useState(false)
  const [savedNotice, setSavedNotice] = useState(false)

  useEffect(() => {
    if (!profileModalOpen || !profile) return
    setDisplayName(profile.display_name ?? authUser?.name ?? '')
    setPrimaryFocus(profile.primary_focus ?? '')
    setRoleOrContext(profile.role_or_context ?? '')
    setPrefs(profile.agent_preferences ?? DEFAULT_AGENT_PREFS)
    setPerms(profile.integration_permissions ?? DEFAULT_PERMS)
    setMokiGoalsText(listToCsv(profile.agent_preferences?.moki?.main_goals))
    setMokiRespText(listToCsv(profile.agent_preferences?.moki?.responsibilities))
    setScoutInterestsText(listToCsv(profile.agent_preferences?.scout?.research_interests))
    setPipCategoriesText(listToCsv(profile.agent_preferences?.pip?.task_categories))
    setSavedNotice(false)
  }, [profileModalOpen, profile, authUser?.name])

  if (!profileModalOpen) return null

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setSavedNotice(false)

    const updatedPrefs: AgentPreferences = {
      ...prefs,
      moki: {
        ...prefs.moki,
        main_goals: csvToList(mokiGoalsText),
        responsibilities: csvToList(mokiRespText),
      },
      scout: {
        ...prefs.scout,
        research_interests: csvToList(scoutInterestsText),
      },
      pip: {
        ...prefs.pip,
        task_categories: csvToList(pipCategoriesText),
      },
    }

    const updated = await saveProfileUpdates({
      display_name: displayName.trim() || null,
      primary_focus: primaryFocus || null,
      role_or_context: roleOrContext.trim() || null,
      agent_preferences: updatedPrefs,
      integration_permissions: {
        ...perms,
        work_email: perms.work_email ?? profile?.integration_permissions?.work_email ?? null,
        work_email_kind: perms.work_email_kind ?? profile?.integration_permissions?.work_email_kind ?? null,
        work_email_verified_at:
          perms.work_email_verified_at ?? profile?.integration_permissions?.work_email_verified_at ?? null,
        external_data_access_active: false,
      },
    })

    setSaving(false)
    if (updated) {
      setSavedNotice(true)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Profile and agent preferences"
    >
      <button
        type="button"
        aria-label="Close profile preferences"
        onClick={() => setProfileModalOpen(false)}
        className="absolute inset-0 bg-plum/35 backdrop-blur-xs"
      />

      <div className="relative z-10 flex max-h-[90dvh] w-full max-w-3xl flex-col overflow-hidden rounded-4xl border border-border bg-ivory shadow-lift">
        <div className="flex items-center justify-between border-b border-border bg-white px-6 py-4">
          <div className="flex items-center gap-3.5">
            <div className="flex size-14 shrink-0 items-center justify-center rounded-2xl bg-ivory ring-1 ring-lavender">
              <MokiCompanion
                expression={
                  (saving
                    ? 'writing'
                    : profileError
                      ? 'oops'
                      : savedNotice
                        ? 'applied'
                        : 'listening') as MokiExpression
                }
                size="sm"
                className="scale-75"
                customisationSlots={mokiCosmetics}
                label="Moki tuning your crew preferences"
              />
            </div>
            <div>
              <h2 className="font-serif text-xl text-plum">Profile &amp; Crew Preferences</h2>
              <p className="text-xs text-plum-soft">
                Stored per account · Moki is tuning Scout, Echo, Pip, and Sunny to match
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setProfileModalOpen(false)}
            aria-label="Close modal"
            className="inline-flex size-9 items-center justify-center rounded-full border border-border bg-ivory text-plum-soft transition-colors hover:text-plum"
          >
            <X className="size-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSave(e)} className="flex-1 space-y-6 overflow-y-auto p-6">
          {profileLoading && !profile ? (
            <p className="text-sm text-plum-soft">Loading your profile...</p>
          ) : (
            <>
              <section className="rounded-3xl border border-border bg-white p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h3 className="font-serif text-lg text-plum">Your context</h3>
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-lavender/60 px-3 py-1 font-rounded text-xs font-medium text-plum">
                      Setup: {(profile?.onboarding_status ?? 'not_started').replace('_', ' ')}
                    </span>
                    {profile?.onboarding_status === 'skipped' ? (
                      <button
                        type="button"
                        disabled={onboardingSubmitting}
                        onClick={() => {
                          setProfileModalOpen(false)
                          void resumeOnboarding()
                        }}
                        className="inline-flex items-center gap-1 rounded-full bg-plum px-3 py-1 text-xs font-medium text-ivory hover:opacity-90"
                      >
                        <RotateCcw className="size-3" aria-hidden="true" />
                        Resume onboarding
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={onboardingSubmitting}
                        onClick={() => void restartOnboarding()}
                        className="inline-flex items-center gap-1 rounded-full border border-border bg-ivory px-3 py-1 text-xs font-medium text-plum hover:bg-lavender/30"
                      >
                        <RotateCcw className="size-3" aria-hidden="true" />
                        Restart setup
                      </button>
                    )}
                  </div>
                </div>

                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <label className="block">
                    <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                      Display name
                    </span>
                    <input
                      type="text"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      placeholder="How Moki greets you"
                      className="mt-1.5 w-full rounded-2xl border border-border bg-ivory/60 px-3.5 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                    />
                  </label>

                  <label className="block">
                    <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                      Primary focus
                    </span>
                    <select
                      value={primaryFocus}
                      onChange={(e) => setPrimaryFocus(e.target.value as PrimaryFocus | '')}
                      className="mt-1.5 w-full rounded-2xl border border-border bg-ivory/60 px-3.5 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                    >
                      <option value="">Not selected</option>
                      <option value="studies">Studies</option>
                      <option value="professional">Professional work</option>
                      <option value="personal">Personal responsibilities</option>
                      <option value="multiple">Multiple areas</option>
                    </select>
                  </label>

                  <label className="block sm:col-span-2">
                    <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                      Role, coursework, or focus summary
                    </span>
                    <input
                      type="text"
                      value={roleOrContext}
                      onChange={(e) => setRoleOrContext(e.target.value)}
                      placeholder="e.g. CS undergrad preparing capstone, or Product Engineer"
                      className="mt-1.5 w-full rounded-2xl border border-border bg-ivory/60 px-3.5 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                    />
                  </label>
                </div>
              </section>

              <section className="rounded-3xl border border-border bg-white p-5">
                <h3 className="font-serif text-lg text-plum">Moki (Coordinator)</h3>
                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <label className="block">
                    <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                      Interaction style
                    </span>
                    <select
                      value={prefs.moki.interaction_style}
                      onChange={(e) =>
                        setPrefs((p) => ({
                          ...p,
                          moki: {
                            ...p.moki,
                            interaction_style: e.target.value as AgentPreferences['moki']['interaction_style'],
                          },
                        }))
                      }
                      className="mt-1.5 w-full rounded-2xl border border-border bg-ivory/60 px-3.5 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                    >
                      <option value="conversational">Conversational</option>
                      <option value="concise">Concise</option>
                      <option value="structured">Structured</option>
                    </select>
                  </label>

                  <label className="flex items-center gap-3 self-end rounded-2xl border border-border bg-ivory/50 px-4 py-2.5">
                    <input
                      type="checkbox"
                      checked={prefs.moki.proactive_suggestions}
                      onChange={(e) =>
                        setPrefs((p) => ({
                          ...p,
                          moki: { ...p.moki, proactive_suggestions: e.target.checked },
                        }))
                      }
                      className="size-4 accent-plum"
                    />
                    <span className="text-sm text-plum">Proactive workspace suggestions</span>
                  </label>

                  <label className="block">
                    <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                      Main goals (comma-separated)
                    </span>
                    <input
                      type="text"
                      value={mokiGoalsText}
                      onChange={(e) => setMokiGoalsText(e.target.value)}
                      placeholder="Ship milestone, pass midterms"
                      className="mt-1.5 w-full rounded-2xl border border-border bg-ivory/60 px-3.5 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                    />
                  </label>

                  <label className="block">
                    <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                      Responsibilities (comma-separated)
                    </span>
                    <input
                      type="text"
                      value={mokiRespText}
                      onChange={(e) => setMokiRespText(e.target.value)}
                      placeholder="Weekly planning, inbox triage"
                      className="mt-1.5 w-full rounded-2xl border border-border bg-ivory/60 px-3.5 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                    />
                  </label>
                </div>
              </section>

              <div className="grid gap-4 md:grid-cols-2">
                <section className="rounded-3xl border border-border bg-white p-5">
                  <h3 className="font-serif text-lg text-plum">Scout (Research)</h3>
                  <div className="mt-3 space-y-3">
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Research depth
                      </span>
                      <select
                        value={prefs.scout.research_depth}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            scout: {
                              ...p.scout,
                              research_depth: e.target.value as AgentPreferences['scout']['research_depth'],
                            },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="concise">Concise brief</option>
                        <option value="balanced">Balanced</option>
                        <option value="deep">Deep synthesis</option>
                      </select>
                    </label>
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Source preference
                      </span>
                      <select
                        value={prefs.scout.source_quality}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            scout: {
                              ...p.scout,
                              source_quality: e.target.value as AgentPreferences['scout']['source_quality'],
                            },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="broad">Broad web &amp; docs</option>
                        <option value="authoritative_only">Authoritative &amp; official</option>
                        <option value="academic_and_official">Academic &amp; official</option>
                      </select>
                    </label>
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Topics (comma-separated)
                      </span>
                      <input
                        type="text"
                        value={scoutInterestsText}
                        onChange={(e) => setScoutInterestsText(e.target.value)}
                        placeholder="Distributed systems, AI agents"
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      />
                    </label>
                  </div>
                </section>

                <section className="rounded-3xl border border-border bg-white p-5">
                  <h3 className="font-serif text-lg text-plum">Echo (Communication)</h3>
                  <div className="mt-3 space-y-3">
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Drafting tone
                      </span>
                      <select
                        value={prefs.echo.tone}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            echo: { ...p.echo, tone: e.target.value as AgentPreferences['echo']['tone'] },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="warm">Warm &amp; natural</option>
                        <option value="professional">Professional</option>
                        <option value="casual">Casual</option>
                        <option value="executive">Executive brief</option>
                      </select>
                    </label>
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Response length
                      </span>
                      <select
                        value={prefs.echo.response_length}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            echo: {
                              ...p.echo,
                              response_length: e.target.value as AgentPreferences['echo']['response_length'],
                            },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="concise">Concise</option>
                        <option value="balanced">Balanced</option>
                        <option value="detailed">Detailed</option>
                      </select>
                    </label>
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Formality
                      </span>
                      <select
                        value={prefs.echo.formality}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            echo: {
                              ...p.echo,
                              formality: e.target.value as AgentPreferences['echo']['formality'],
                            },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="casual">Casual</option>
                        <option value="neutral">Neutral</option>
                        <option value="formal">Formal</option>
                      </select>
                    </label>
                  </div>
                </section>

                <section className="rounded-3xl border border-border bg-white p-5">
                  <h3 className="font-serif text-lg text-plum">Sunny (Schedule)</h3>
                  <div className="mt-3 space-y-3">
                    <div className="grid grid-cols-2 gap-3">
                      <label className="block">
                        <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                          Day starts
                        </span>
                        <input
                          type="time"
                          value={prefs.sunny.work_start}
                          onChange={(e) =>
                            setPrefs((p) => ({
                              ...p,
                              sunny: { ...p.sunny, work_start: e.target.value },
                            }))
                          }
                          className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                        />
                      </label>
                      <label className="block">
                        <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                          Day ends
                        </span>
                        <input
                          type="time"
                          value={prefs.sunny.work_end}
                          onChange={(e) =>
                            setPrefs((p) => ({
                              ...p,
                              sunny: { ...p.sunny, work_end: e.target.value },
                            }))
                          }
                          className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                        />
                      </label>
                    </div>
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Block style
                      </span>
                      <select
                        value={prefs.sunny.schedule_style}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            sunny: {
                              ...p.sunny,
                              schedule_style: e.target.value as AgentPreferences['sunny']['schedule_style'],
                            },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="balanced">Balanced mix</option>
                        <option value="deep_work_blocks">Deep focus blocks</option>
                        <option value="light_buffers">Lighter day with buffers</option>
                      </select>
                    </label>
                  </div>
                </section>

                <section className="rounded-3xl border border-border bg-white p-5">
                  <h3 className="font-serif text-lg text-plum">Pip (Tasks)</h3>
                  <div className="mt-3 space-y-3">
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Priority bias
                      </span>
                      <select
                        value={prefs.pip.priority_bias}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            pip: {
                              ...p.pip,
                              priority_bias: e.target.value as AgentPreferences['pip']['priority_bias'],
                            },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="deadline_driven">Deadline driven</option>
                        <option value="balanced">Balanced</option>
                        <option value="impact_first">Impact first</option>
                      </select>
                    </label>
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Reminder style
                      </span>
                      <select
                        value={prefs.pip.reminder_style}
                        onChange={(e) =>
                          setPrefs((p) => ({
                            ...p,
                            pip: {
                              ...p.pip,
                              reminder_style: e.target.value as AgentPreferences['pip']['reminder_style'],
                            },
                          }))
                        }
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      >
                        <option value="standard">Standard</option>
                        <option value="early_warnings">Early warnings</option>
                        <option value="minimal">Minimal</option>
                      </select>
                    </label>
                    <label className="block">
                      <span className="font-rounded text-xs uppercase tracking-wider text-plum-soft">
                        Focus buckets (comma-separated)
                      </span>
                      <input
                        type="text"
                        value={pipCategoriesText}
                        onChange={(e) => setPipCategoriesText(e.target.value)}
                        placeholder="Coursework, Clients, Errands"
                        className="mt-1 w-full rounded-2xl border border-border bg-ivory/60 px-3 py-2 text-sm text-plum focus:border-plum focus:bg-white focus:outline-none"
                      />
                    </label>
                  </div>
                </section>
              </div>

              <section className="rounded-3xl border border-border bg-white p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-serif text-lg text-plum">Integration &amp; Permission Readiness</h3>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {perms.work_email ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100/90 px-3 py-1 font-rounded text-xs font-medium text-emerald-900">
                        <Mail className="size-3" aria-hidden="true" />
                        Connected {perms.work_email_kind === 'student' ? 'student' : 'org'} mail · {perms.work_email}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-ivory px-3 py-1 font-rounded text-xs font-medium text-plum-soft border border-border">
                        <Mail className="size-3" aria-hidden="true" />
                        No student / org mail linked yet
                      </span>
                    )}
                    <span
                      title="Direct Google Workspace inbox polling is off by design so Moki never reads personal Gmail without explicit consent."
                      className="inline-flex items-center gap-1 rounded-full bg-lavender/40 px-3 py-1 font-rounded text-xs font-medium text-plum"
                    >
                      <ShieldCheck className="size-3" aria-hidden="true" />
                      Direct Google OAuth off (privacy guard)
                    </span>
                  </div>
                </div>
                <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs text-plum-soft">
                    These preferences tell Moki what you want prepared. Direct third-party Google OAuth inbox polling
                    stays off by default for privacy (this is intentional, not an error). To plan from academic or work
                    notices, connect your student or organizational email in{' '}
                    <span className="font-medium text-plum">My Schedule</span>.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      setProfileModalOpen(false)
                      setView('schedule')
                    }}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-border bg-ivory/70 px-3 py-1 font-rounded text-xs font-medium text-plum transition-colors hover:bg-lavender/30"
                  >
                    <Calendar className="size-3" aria-hidden="true" />
                    {perms.work_email ? 'Manage in My Schedule' : 'Connect in My Schedule'}
                  </button>
                </div>
                <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
                  <label className="flex items-center gap-2.5 rounded-2xl border border-border bg-ivory/50 px-3.5 py-2.5 text-sm text-plum">
                    <input
                      type="checkbox"
                      checked={perms.gmail_notifications_interest}
                      onChange={(e) =>
                        setPerms((prev) => ({ ...prev, gmail_notifications_interest: e.target.checked }))
                      }
                      className="size-4 accent-plum"
                    />
                    Gmail notification reading interest
                  </label>
                  <label className="flex items-center gap-2.5 rounded-2xl border border-border bg-ivory/50 px-3.5 py-2.5 text-sm text-plum">
                    <input
                      type="checkbox"
                      checked={perms.google_calendar_interest}
                      onChange={(e) =>
                        setPerms((prev) => ({ ...prev, google_calendar_interest: e.target.checked }))
                      }
                      className="size-4 accent-plum"
                    />
                    Google Calendar sync interest
                  </label>
                  <label className="flex items-center gap-2.5 rounded-2xl border border-border bg-ivory/50 px-3.5 py-2.5 text-sm text-plum">
                    <input
                      type="checkbox"
                      checked={perms.academic_calendar_interest}
                      onChange={(e) =>
                        setPerms((prev) => ({ ...prev, academic_calendar_interest: e.target.checked }))
                      }
                      className="size-4 accent-plum"
                    />
                    Academic schedule interest
                  </label>
                  <label className="flex items-center gap-2.5 rounded-2xl border border-border bg-ivory/50 px-3.5 py-2.5 text-sm text-plum">
                    <input
                      type="checkbox"
                      checked={perms.proactive_suggestions_approved}
                      onChange={(e) =>
                        setPerms((prev) => ({ ...prev, proactive_suggestions_approved: e.target.checked }))
                      }
                      className="size-4 accent-plum"
                    />
                    Allow proactive plan prompts
                  </label>
                </div>
              </section>
            </>
          )}

          {profileError && (
            <p className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
              {profileError}
            </p>
          )}

          {savedNotice && (
            <p className="inline-flex items-center gap-1.5 rounded-full bg-mint px-4 py-1.5 text-xs font-semibold text-plum">
              <Check className="size-3.5" aria-hidden="true" />
              Preferences saved to your profile.
            </p>
          )}

          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border pt-4">
            <button
              type="button"
              onClick={() => setProfileModalOpen(false)}
              className="rounded-full border border-border bg-white px-5 py-2.5 text-sm font-medium text-plum hover:bg-ivory"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={saving || profileLoading}
              className="inline-flex items-center gap-2 rounded-full bg-plum px-5 py-2.5 text-sm font-medium text-ivory transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              <Save className="size-4" aria-hidden="true" />
              {saving ? 'Saving...' : 'Save preferences'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
