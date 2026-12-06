'use client'

import { Activity } from 'lucide-react'
import { agentById } from '@/lib/moki-data'
import { useMoki } from '../moki-store'
import { AgentAvatar, Card, EmptyState, PageHeader } from '../shared'

export function ActivityView() {
  const { activities, setView } = useMoki()

  return (
    <div>
      <PageHeader
        eyebrow="Activity"
        title="What your crew has been up to."
        description="A live log of real actions performed by Scout, Sunny, Pip, and Echo in your workspace."
      />
      {activities.length === 0 ? (
        <EmptyState
          icon={Activity}
          tone="bg-butter"
          title="No activity yet"
          body="Ask Moki anything in chat — or create tasks and weekly plans — to see live crew actions recorded here."
          action={
            <button
              type="button"
              onClick={() => setView('chat')}
              className="rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory"
            >
              Open Ask Moki
            </button>
          }
        />
      ) : (
        <Card>
          <ol className="relative">
            {activities.map((item, i) => {
              const agent = agentById(item.agent)
              return (
                <li key={item.id} className="relative flex gap-4 pb-6 last:pb-0">
                  {i < activities.length - 1 && (
                    <span aria-hidden="true" className="absolute left-5 top-11 h-[calc(100%-2.75rem)] w-px bg-border" />
                  )}
                  <AgentAvatar id={item.agent} />
                  <div className="flex-1 rounded-2xl px-1 pt-1">
                    <p className="text-plum">
                      <span className="font-semibold">{agent.nickname}</span>{' '}
                      {item.text.charAt(0).toLowerCase() + item.text.slice(1)}
                    </p>
                    <p className="mt-1 font-rounded text-xs text-plum-soft">
                      {agent.name} · {item.time}
                    </p>
                  </div>
                </li>
              )
            })}
          </ol>
        </Card>
      )}
    </div>
  )
}
