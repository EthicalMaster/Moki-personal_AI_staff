'use client'

import { useState } from 'react'
import { BrainCircuit, Plus, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { Memory } from '@/lib/moki-data'
import type { MemoryCategory } from '@/workflow/types'
import { useMoki } from '../moki-store'
import { EmptyState, PageHeader } from '../shared'

const categoryTone: Record<Memory['category'], string> = {
  Preferences: 'bg-lavender',
  People: 'bg-peach',
  Goals: 'bg-mint',
  Routines: 'bg-butter',
}

const categories = ['All', 'Preferences', 'People', 'Goals', 'Routines'] as const
const editableCategories: MemoryCategory[] = ['Preferences', 'People', 'Goals', 'Routines']

export function MemoryView() {
  const { memories, addMemory, removeMemory } = useMoki()
  const [cat, setCat] = useState<(typeof categories)[number]>('All')
  const [adding, setAdding] = useState(false)
  const [newCategory, setNewCategory] = useState<MemoryCategory>('Preferences')
  const [newText, setNewText] = useState('')
  const [saving, setSaving] = useState(false)

  const visible = memories.filter((m) => cat === 'All' || m.category === cat)

  async function submitMemory(e: React.FormEvent) {
    e.preventDefault()
    if (!newText.trim() || saving) return
    setSaving(true)
    try {
      await addMemory(newCategory, newText.trim())
      setNewText('')
      setAdding(false)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Memory"
        title="Things Moki knows about you."
        description="Save real preferences, goals, and notes for your workspace. Forget anything, anytime."
        action={
          <button
            type="button"
            onClick={() => setAdding((v) => !v)}
            className="inline-flex items-center gap-2 self-start rounded-full bg-plum px-5 py-3 text-sm font-semibold text-ivory shadow-soft transition-all hover:-translate-y-0.5 hover:shadow-lift"
          >
            <Plus className="size-4" aria-hidden="true" /> Add memory
          </button>
        }
      />

      {adding && (
        <form onSubmit={submitMemory} className="mb-6 animate-pop-in rounded-[1.75rem] border border-border bg-white p-5 shadow-soft">
          <div className="flex flex-col gap-3 sm:flex-row">
            <select
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value as MemoryCategory)}
              aria-label="Memory category"
              className="rounded-full border border-input bg-ivory px-4 py-2.5 text-sm text-plum"
            >
              {editableCategories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <input
              value={newText}
              onChange={(e) => setNewText(e.target.value)}
              placeholder="e.g. Prefer short bullet summaries and no meetings before 10 AM."
              className="flex-1 rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
            />
            <button
              type="submit"
              disabled={!newText.trim() || saving}
              className="rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory disabled:opacity-40"
            >
              {saving ? 'Saving…' : 'Save'}
            </button>
          </div>
        </form>
      )}

      <div className="mb-6 flex flex-wrap gap-2" role="tablist" aria-label="Memory categories">
        {categories.map((c) => (
          <button
            key={c}
            type="button"
            role="tab"
            aria-selected={cat === c}
            onClick={() => setCat(c)}
            className={cn(
              'rounded-full border px-4 py-2 text-sm font-medium transition-all',
              cat === c ? 'border-plum bg-plum text-ivory' : 'border-border bg-white text-plum hover:bg-muted',
            )}
          >
            {c}
          </button>
        ))}
      </div>

      {visible.length === 0 ? (
        <EmptyState
          icon={BrainCircuit}
          title="A fresh slate"
          body="No saved memories yet. Add a preference or context note above whenever you want Moki to remember it."
        />
      ) : (
        <ul className="columns-1 gap-4 sm:columns-2 xl:columns-3">
          {visible.map((m) => (
            <li
              key={m.id}
              className="group relative mb-4 break-inside-avoid rounded-[1.5rem] border border-border bg-white p-5 shadow-soft transition-transform hover:-translate-y-0.5"
            >
              <span className={cn('rounded-full px-2.5 py-1 font-rounded text-xs text-plum', categoryTone[m.category])}>
                {m.category}
              </span>
              <p className="mt-3 font-serif text-lg leading-snug text-plum">{m.text}</p>
              <p className="mt-3 font-rounded text-xs text-plum-soft">Saved {m.learned}</p>
              <button
                type="button"
                onClick={() => removeMemory(m.id)}
                className="absolute right-3 top-3 rounded-full p-1.5 text-plum-soft opacity-0 transition-opacity hover:bg-muted focus-visible:opacity-100 group-hover:opacity-100"
                aria-label="Forget this memory"
              >
                <X className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
