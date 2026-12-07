'use client'

import Image from 'next/image'
import { useState } from 'react'
import { Lock, Sparkles } from 'lucide-react'
import { cn } from '@/lib/utils'
import { agents, type AgentId } from '@/lib/moki-data'
import { useMoki } from '../moki-store'
import { PageHeader } from '../shared'

const starterCommands: Record<AgentId, string> = {
  research: '/scout Compare Notion, Linear, and Asana for small product teams',
  planner: '/sunny',
  task: '/pip Schedule a 1-hour project review tomorrow at 10 AM',
  communication: '/echo Write a clear, warm weekly status update email for my team',
}

export function AgentsView() {
  const { setView, sendMessage, activities, thinking, progressionState, unlockSage } = useMoki()
  const [unlockingSage, setUnlockingSage] = useState(false)
  const prog = progressionState?.progression
  const sageReq = progressionState?.sage_requirement
  const sageUnlocked = Boolean(prog?.sage_unlocked)
  const [paused, setPaused] = useState<Record<AgentId, boolean>>({
    research: false,
    planner: false,
    task: false,
    communication: false,
  })

  return (
    <div>
      <PageHeader
        eyebrow="My Agents"
        title="Your crew, at your service."
        description="Each specialist runs a real backend workflow. Pause one any time, or hand it a job directly."
      />
      <ul className="grid gap-5 md:grid-cols-2">
        {agents.map((a) => {
          const Icon = a.icon
          const isPaused = paused[a.id]
          const isWorking = Boolean(thinking?.includes(a.id))
          const agentLogs = activities.filter((item) => item.agent === a.id)
          const latestAction = agentLogs[0]?.text

          return (
            <li
              key={a.id}
              className={cn(
                'group flex flex-col gap-5 rounded-[2rem] p-6 transition-all duration-300 hover:shadow-lift sm:flex-row',
                a.bg,
                isPaused && 'opacity-60 saturate-50',
              )}
            >
              <div className="relative size-32 shrink-0 self-center overflow-hidden rounded-3xl bg-white/50 sm:self-start">
                <Image
                  src={a.image}
                  alt={`${a.name} illustration`}
                  fill
                  sizes="128px"
                  className="scale-[1.7] object-cover mix-blend-multiply transition-transform duration-500 group-hover:rotate-3 group-hover:scale-[1.85]"
                />
              </div>
              <div className="flex flex-1 flex-col">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="flex items-center gap-2 font-serif text-2xl text-plum">
                      {a.nickname}
                      <Icon className="size-5 text-plum/60" aria-hidden="true" />
                    </h2>
                    <p className="font-rounded text-sm text-plum-soft">
                      {a.name} · {a.role}
                    </p>
                  </div>
                  <label className="flex cursor-pointer items-center gap-2">
                    <span className="sr-only">{isPaused ? `Resume ${a.nickname}` : `Pause ${a.nickname}`}</span>
                    <input
                      type="checkbox"
                      role="switch"
                      checked={!isPaused}
                      onChange={() => setPaused((p) => ({ ...p, [a.id]: !p[a.id] }))}
                      className="peer sr-only"
                    />
                    <span className="relative h-6 w-11 rounded-full bg-plum/20 transition-colors after:absolute after:left-0.5 after:top-0.5 after:size-5 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:bg-plum peer-checked:after:translate-x-5 peer-focus-visible:ring-4 peer-focus-visible:ring-white" />
                  </label>
                </div>
                <p className="mt-3 text-sm leading-relaxed text-plum/80">{a.description}</p>
                <p className="mt-2 font-rounded text-xs text-plum-soft">
                  {isWorking
                    ? 'Currently working…'
                    : latestAction
                      ? `Last action: ${latestAction}`
                      : `Ready · ${agentLogs.length} actions logged`}
                </p>
                <ul className="mt-4 flex flex-wrap gap-1.5" aria-label={`${a.nickname} skills`}>
                  {a.skills.map((s) => (
                    <li key={s} className="rounded-full bg-white/70 px-2.5 py-1 font-rounded text-xs text-plum">
                      {s}
                    </li>
                  ))}
                </ul>
                <button
                  type="button"
                  disabled={isPaused || !!thinking}
                  onClick={() => {
                    sendMessage(starterCommands[a.id])
                    setView('chat')
                  }}
                  className="mt-5 self-start rounded-full bg-plum px-4 py-2 text-sm font-semibold text-ivory transition-transform hover:-translate-y-0.5 disabled:opacity-40"
                >
                  {isPaused ? 'Paused' : `Give ${a.nickname} a job`}
                </button>
              </div>
            </li>
          )
        })}

        {/* Hidden Study & Learning Specialist: Sage */}
        <li
          className={cn(
            'group flex flex-col justify-between gap-4 rounded-[2rem] border p-6 transition-all duration-300 md:col-span-2 sm:flex-row sm:items-center',
            sageUnlocked
              ? 'border-mint bg-mint/45 hover:shadow-lift'
              : 'border-dashed border-plum/25 bg-lavender/35',
          )}
        >
          <div className="flex items-start gap-4">
            <span
              className={cn(
                'flex size-14 shrink-0 items-center justify-center rounded-2xl',
                sageUnlocked ? 'bg-plum text-butter' : 'bg-plum/10 text-plum',
              )}
            >
              {sageUnlocked ? <Sparkles className="size-7" /> : <Lock className="size-7" />}
            </span>
            <div>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/80 px-2.5 py-0.5 font-rounded text-xs font-semibold text-plum">
                {sageUnlocked ? 'Secret Agent Unlocked' : 'Hidden Study Specialist'}
              </span>
              <h2 className="mt-1.5 font-serif text-2xl text-plum">
                {sageUnlocked ? 'Sage — Deep-Learning Mentor' : '??? — Mystery Study Agent'}
              </h2>
              <p className="mt-1 max-w-xl text-sm text-plum/80">
                {sageUnlocked
                  ? 'Teaches complex concepts Feynman-style, runs active-recall practice quizzes, and plans 25-minute study drills.'
                  : `Stay distraction-free to unlock Sage: reach ${sageReq?.coins ?? 500} Moki Coins (${prog?.moki_coins ?? 0}/${sageReq?.coins ?? 500}) and a ${sageReq?.streak ?? 5}-day streak (${prog?.current_streak ?? 0}/${sageReq?.streak ?? 5}).`}
              </p>
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap gap-2">
            {sageUnlocked ? (
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={!!thinking}
                  onClick={() => {
                    sendMessage('/sage Help me master my hardest subject with an active-recall quiz')
                    setView('chat')
                  }}
                  className="rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory transition-transform hover:-translate-y-0.5 disabled:opacity-40"
                >
                  Study with Sage
                </button>
                <button
                  type="button"
                  disabled={!!thinking}
                  onClick={() => {
                    sendMessage('/sage Summarize my uploaded study notes and build a spaced revision plan')
                    setView('chat')
                  }}
                  className="rounded-full border border-border bg-white px-4 py-2.5 text-sm font-semibold text-plum transition-colors hover:bg-ivory disabled:opacity-40"
                >
                  Revision Plan
                </button>
                <button
                  type="button"
                  onClick={() => setView('memory')}
                  className="rounded-full border border-border bg-white px-4 py-2.5 text-sm font-medium text-plum transition-colors hover:bg-ivory"
                >
                  Upload Notes
                </button>
              </div>
            ) : sageReq?.eligible ? (
              <button
                type="button"
                disabled={unlockingSage}
                onClick={async () => {
                  setUnlockingSage(true)
                  await unlockSage()
                  setUnlockingSage(false)
                }}
                className="rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory shadow-soft"
              >
                {unlockingSage ? 'Unlocking…' : `Unlock Sage (${sageReq.coins} Coins)`}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setView('activity')}
                className="rounded-full border border-plum/20 bg-white px-5 py-2.5 text-sm font-semibold text-plum hover:bg-ivory"
              >
                Open Focus Arena
              </button>
            )}
          </div>
        </li>
      </ul>
    </div>
  )
}
