'use client'

import { useState } from 'react'
import {
  BookOpen,
  BrainCircuit,
  Check,
  FileUp,
  History,
  MessageSquareText,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  UserCheck,
  X,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import type { Memory } from '@/lib/moki-data'
import type { MemoryAgentId, MemoryBucket, MemoryCategory } from '@/workflow/types'
import { useMoki } from '../moki-store'
import { EmptyState, PageHeader } from '../shared'

const categoryTone: Record<Memory['category'], string> = {
  Preferences: 'bg-lavender',
  People: 'bg-peach',
  Goals: 'bg-mint',
  Routines: 'bg-butter',
}

const bucketMeta: Array<{
  id: 'all' | MemoryBucket
  label: string
  subtitle: string
  icon: typeof BrainCircuit
}> = [
  { id: 'all', label: 'All Memory', subtitle: 'Everything Moki stores for you', icon: BrainCircuit },
  { id: 'profile', label: 'Personal Profile', subtitle: 'Goals, preferences & routines', icon: UserCheck },
  { id: 'knowledge', label: 'Knowledge Docs', subtitle: 'Uploaded study notes & guides', icon: BookOpen },
  { id: 'experience', label: 'Experience', subtitle: 'Completed tasks & decisions', icon: History },
  { id: 'conversation', label: 'Conversation', subtitle: 'Thread summaries & follow-ups', icon: MessageSquareText },
]

const editableCategories: MemoryCategory[] = ['Preferences', 'People', 'Goals', 'Routines']
const allAgents: MemoryAgentId[] = ['moki', 'scout', 'sunny', 'pip', 'echo', 'sage']

export function MemoryView() {
  const { memories, messages, tasks, addMemory, editMemory, uploadKnowledgeDoc, removeMemory, setView } =
    useMoki()
  const [activeBucket, setActiveBucket] = useState<'all' | MemoryBucket>('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [adding, setAdding] = useState(false)
  const [uploading, setUploading] = useState(false)

  const [newCategory, setNewCategory] = useState<MemoryCategory>('Preferences')
  const [newBucket, setNewBucket] = useState<MemoryBucket>('profile')
  const [newTitle, setNewTitle] = useState('')
  const [newText, setNewText] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [docTitle, setDocTitle] = useState('')
  const [docContent, setDocContent] = useState('')
  const [docAccess, setDocAccess] = useState<MemoryAgentId[]>(['moki', 'sage', 'scout', 'echo'])
  const [uploadingBusy, setUploadingBusy] = useState(false)

  const [editingId, setEditingId] = useState<string | null>(null)
  const [editTitle, setEditTitle] = useState('')
  const [editText, setEditText] = useState('')
  const [editConfidence, setEditConfidence] = useState<'confirmed' | 'inferred'>('confirmed')
  const [editAccess, setEditAccess] = useState<MemoryAgentId[]>(allAgents)
  const [editSaving, setEditSaving] = useState(false)

  const queryLower = searchQuery.trim().toLowerCase()
  const visible = memories.filter((m) => {
    if (activeBucket !== 'all' && m.bucket !== activeBucket) return false
    if (!queryLower) return true
    return (
      m.text.toLowerCase().includes(queryLower) ||
      (m.title ?? '').toLowerCase().includes(queryLower) ||
      m.category.toLowerCase().includes(queryLower)
    )
  })

  const conversationTurns = messages.filter((msg) => msg.role === 'user').slice(-6).reverse()
  const completedOutcomes = tasks.filter((t) => t.done).slice(0, 6)

  async function submitMemory(e: React.FormEvent) {
    e.preventDefault()
    if (!newText.trim() || saving) return
    setSaving(true)
    setError(null)
    try {
      await addMemory(newCategory, newText.trim(), {
        bucket: newBucket,
        title: newTitle.trim() || null,
        confidence: 'confirmed',
        agentAccess: allAgents,
      })
      setNewTitle('')
      setNewText('')
      setAdding(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save memory.')
    } finally {
      setSaving(false)
    }
  }

  async function submitKnowledgeUpload(e: React.FormEvent) {
    e.preventDefault()
    if (!docTitle.trim() || !docContent.trim() || uploadingBusy) return
    setUploadingBusy(true)
    setError(null)
    try {
      await uploadKnowledgeDoc({
        title: docTitle.trim(),
        content: docContent.trim(),
        sourceLabel: docTitle.trim(),
        agentAccess: docAccess,
      })
      setDocTitle('')
      setDocContent('')
      setUploading(false)
      setActiveBucket('knowledge')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to upload study document.')
    } finally {
      setUploadingBusy(false)
    }
  }

  function handleFilePick(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    if (file.size > 50_000) {
      setError('Please upload a text or Markdown file under 50 KB so agents can ground on it cleanly.')
      return
    }
    const reader = new FileReader()
    reader.onload = () => {
      const content = typeof reader.result === 'string' ? reader.result : ''
      if (!docTitle.trim()) {
        setDocTitle(file.name.replace(/\.[^.]+$/, ''))
      }
      setDocContent(content.slice(0, 20_000))
      setError(null)
    }
    reader.readAsText(file)
  }

  async function submitEdit(e: React.FormEvent) {
    e.preventDefault()
    if (!editingId || !editText.trim() || editSaving) return
    setEditSaving(true)
    setError(null)
    try {
      await editMemory(editingId, {
        title: editTitle.trim() || null,
        text: editText.trim(),
        confidence: editConfidence,
        agentAccess: editAccess,
      })
      setEditingId(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update memory.')
    } finally {
      setEditSaving(false)
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Memory Centre"
        title="Things Moki knows — under your control."
        description="Four dedicated memory layers: Personal Profile, Knowledge Docs, Experience outcomes, and Conversation summaries. Inspect, edit, or revoke agent access anytime."
        action={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                setUploading((v) => !v)
                setAdding(false)
              }}
              className="inline-flex items-center gap-2 rounded-full border border-border bg-white px-4 py-2.5 text-sm font-semibold text-plum shadow-soft transition-all hover:bg-muted"
            >
              <FileUp className="size-4" aria-hidden="true" /> Upload Knowledge
            </button>
            <button
              type="button"
              onClick={() => {
                setAdding((v) => !v)
                setUploading(false)
              }}
              className="inline-flex items-center gap-2 self-start rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory shadow-soft transition-all hover:-translate-y-0.5 hover:shadow-lift"
            >
              <Plus className="size-4" aria-hidden="true" /> Add memory
            </button>
          </div>
        }
      />

      {error && (
        <p role="alert" className="mb-4 rounded-2xl border border-destructive/30 bg-peach/40 px-4 py-2.5 text-xs text-plum">
          {error}
        </p>
      )}

      {adding && (
        <form onSubmit={submitMemory} className="mb-6 animate-pop-in rounded-[1.75rem] border border-border bg-white p-5 shadow-soft space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <select
              value={newBucket}
              onChange={(e) => setNewBucket(e.target.value as MemoryBucket)}
              aria-label="Memory layer"
              className="rounded-full border border-input bg-ivory px-4 py-2.5 text-sm text-plum"
            >
              <option value="profile">Personal Profile</option>
              <option value="knowledge">Knowledge Note</option>
              <option value="experience">Experience Note</option>
              <option value="conversation">Conversation Summary</option>
            </select>
            <select
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value as MemoryCategory)}
              aria-label="Memory tag"
              className="rounded-full border border-input bg-ivory px-4 py-2.5 text-sm text-plum"
            >
              {editableCategories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <input
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="Short title (optional)"
              className="rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
            />
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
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

      {uploading && (
        <form onSubmit={submitKnowledgeUpload} className="mb-6 animate-pop-in rounded-[1.75rem] border border-mint bg-white p-5 shadow-soft space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-serif text-lg text-plum">Upload Study Material or Reference Notes</h2>
              <p className="text-xs text-plum-soft">
                Saved to Knowledge Memory so Sage, Scout, Echo, and Moki can ground explanations in your notes.
              </p>
            </div>
            <label className="cursor-pointer rounded-full border border-border bg-ivory px-3.5 py-1.5 text-xs font-semibold text-plum hover:bg-muted">
              Choose .txt / .md file
              <input type="file" accept=".txt,.md,.csv,.json" onChange={handleFilePick} className="sr-only" />
            </label>
          </div>
          <input
            value={docTitle}
            onChange={(e) => setDocTitle(e.target.value)}
            placeholder="Document or course title (e.g. Linear Algebra Eigenvalues Notes)"
            required
            className="w-full rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
          />
          <textarea
            value={docContent}
            onChange={(e) => setDocContent(e.target.value)}
            placeholder="Paste syllabus, lecture notes, key concepts, or summary..."
            rows={4}
            required
            className="w-full rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <span className="font-medium text-plum-soft">Permitted agents:</span>
              {allAgents.map((ag) => {
                const active = docAccess.includes(ag)
                return (
                  <button
                    key={ag}
                    type="button"
                    onClick={() =>
                      setDocAccess((prev) =>
                        prev.includes(ag) ? prev.filter((x) => x !== ag) : [...prev, ag],
                      )
                    }
                    className={cn(
                      'rounded-full px-2.5 py-1 font-rounded text-[11px] capitalize transition-colors',
                      active ? 'bg-plum text-ivory' : 'border border-border bg-ivory text-plum-soft',
                    )}
                  >
                    {ag}
                  </button>
                )
              })}
            </div>
            <button
              type="submit"
              disabled={!docTitle.trim() || !docContent.trim() || uploadingBusy}
              className="rounded-full bg-plum px-5 py-2 text-sm font-semibold text-ivory disabled:opacity-40"
            >
              {uploadingBusy ? 'Uploading…' : 'Save to Knowledge'}
            </button>
          </div>
        </form>
      )}

      <div className="mb-5 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap gap-2" role="tablist" aria-label="Memory layers">
          {bucketMeta.map((b) => {
            const Icon = b.icon
            const count = b.id === 'all' ? memories.length : memories.filter((m) => m.bucket === b.id).length
            return (
              <button
                key={b.id}
                type="button"
                role="tab"
                aria-selected={activeBucket === b.id}
                onClick={() => setActiveBucket(b.id)}
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs font-medium transition-all',
                  activeBucket === b.id
                    ? 'border-plum bg-plum text-ivory'
                    : 'border-border bg-white text-plum hover:bg-muted',
                )}
              >
                <Icon className="size-3.5" aria-hidden="true" />
                {b.label}
                <span className="rounded-full bg-black/10 px-1.5 py-0.5 text-[10px]">{count}</span>
              </button>
            )
          })}
        </div>

        <label className="relative flex items-center">
          <Search className="pointer-events-none absolute left-3 size-3.5 text-plum-soft" aria-hidden="true" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search saved memory…"
            className="w-full rounded-full border border-input bg-white py-2 pl-9 pr-4 text-xs text-plum focus:outline-none focus:ring-2 focus:ring-lavender sm:w-56"
          />
        </label>
      </div>

      {activeBucket === 'experience' && completedOutcomes.length > 0 && (
        <div className="mb-6 rounded-[1.5rem] border border-border bg-white/80 p-4 shadow-soft">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-serif text-base text-plum">Recent Task Outcomes</h3>
            <button
              type="button"
              onClick={() => setView('tasks')}
              className="rounded-full border border-border bg-ivory px-3 py-1 text-xs font-medium text-plum hover:bg-muted"
            >
              View My Tasks
            </button>
          </div>
          <ul className="mt-3 space-y-2">
            {completedOutcomes.map((t) => (
              <li key={t.id} className="flex items-center justify-between gap-2 rounded-xl bg-ivory px-3 py-2 text-xs text-plum">
                <span className="font-medium">Completed: {t.title}</span>
                <span className="font-rounded text-[11px] text-plum-soft">{t.due}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {activeBucket === 'conversation' && conversationTurns.length > 0 && (
        <div className="mb-6 rounded-[1.5rem] border border-border bg-white/80 p-4 shadow-soft">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-serif text-base text-plum">Recent Conversation Context</h3>
            <button
              type="button"
              onClick={() => setView('chat')}
              className="rounded-full border border-border bg-ivory px-3 py-1 text-xs font-medium text-plum hover:bg-muted"
            >
              Continue in Ask Moki
            </button>
          </div>
          <ul className="mt-3 space-y-2">
            {conversationTurns.map((turn) => (
              <li key={turn.id} className="rounded-xl bg-ivory px-3 py-2 text-xs text-plum">
                <span className="font-semibold">You asked:</span> {turn.text.slice(0, 140)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {visible.length === 0 ? (
        <EmptyState
          icon={BrainCircuit}
          title="Nothing in this memory layer yet"
          body="Add a preference, upload study material for Knowledge Memory, or complete tasks to build verified Experience records."
        />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visible.map((m) => (
            <li
              key={m.id}
              className="group relative flex flex-col justify-between rounded-[1.5rem] border border-border bg-white p-5 shadow-soft transition-transform hover:-translate-y-0.5"
            >
              <div>
                <div className="flex flex-wrap items-center gap-1.5 pr-14">
                  <span className={cn('rounded-full px-2.5 py-0.5 font-rounded text-[11px] text-plum', categoryTone[m.category])}>
                    {m.bucket === 'profile' ? m.category : m.bucket}
                  </span>
                  <span
                    className={cn(
                      'inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-rounded text-[10px] font-medium',
                      m.confidence === 'confirmed'
                        ? 'bg-emerald-100 text-emerald-900'
                        : 'bg-butter/80 text-plum',
                    )}
                  >
                    {m.confidence === 'confirmed' ? (
                      <ShieldCheck className="size-3" aria-hidden="true" />
                    ) : (
                      <Sparkles className="size-3" aria-hidden="true" />
                    )}
                    {m.confidence === 'confirmed' ? 'Confirmed' : 'Inferred'}
                  </span>
                </div>

                {m.title && <h3 className="mt-2 font-serif text-base font-medium text-plum">{m.title}</h3>}
                <p className="mt-2 text-sm leading-relaxed text-plum">{m.text}</p>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-3 font-rounded text-[11px] text-plum-soft">
                <span>
                  {m.sourceLabel || m.sourceType.replace(/_/g, ' ')} · {m.learned}
                </span>
                <span className="capitalize">Agents: {m.agentAccess.join(', ')}</span>
              </div>

              <div className="absolute right-3 top-3 flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => {
                    setEditingId(m.id)
                    setEditTitle(m.title ?? '')
                    setEditText(m.text)
                    setEditConfidence(m.confidence)
                    setEditAccess(m.agentAccess)
                  }}
                  className="rounded-full p-1.5 text-plum-soft opacity-75 transition-opacity hover:bg-lavender/50 hover:text-plum group-hover:opacity-100"
                  aria-label="Edit memory"
                >
                  <Pencil className="size-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => removeMemory(m.id)}
                  className="rounded-full p-1.5 text-plum-soft opacity-75 transition-opacity hover:bg-peach/50 hover:text-plum group-hover:opacity-100"
                  aria-label="Forget this memory"
                >
                  <X className="size-4" />
                </button>
              </div>

              {editingId === m.id && (
                <form onSubmit={submitEdit} className="mt-3 space-y-2 border-t border-border pt-3">
                  <input
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    placeholder="Title (optional)"
                    className="w-full rounded-xl border border-input bg-ivory px-3 py-1.5 text-xs text-plum"
                  />
                  <textarea
                    value={editText}
                    onChange={(e) => setEditText(e.target.value)}
                    rows={3}
                    required
                    className="w-full rounded-xl border border-input bg-ivory px-3 py-1.5 text-xs text-plum"
                  />
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <button
                      type="button"
                      onClick={() =>
                        setEditConfidence((c) => (c === 'confirmed' ? 'inferred' : 'confirmed'))
                      }
                      className="rounded-full border border-border bg-ivory px-2.5 py-1 font-medium text-plum"
                    >
                      Mark {editConfidence === 'confirmed' ? 'inferred' : 'confirmed'}
                    </button>
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-full border border-border px-2.5 py-1 text-plum"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={editSaving}
                        className="inline-flex items-center gap-1 rounded-full bg-plum px-3 py-1 font-semibold text-ivory"
                      >
                        <Check className="size-3" aria-hidden="true" />
                        {editSaving ? 'Saving…' : 'Save'}
                      </button>
                    </div>
                  </div>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
