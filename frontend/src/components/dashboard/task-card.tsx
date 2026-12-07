'use client'

import { useState } from 'react'
import { AlertTriangle, Check, Clock, Pencil, Trash2, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { Priority, Task } from '@/lib/moki-data'
import { AgentPill } from './shared'
import { useMoki } from './moki-store'

const priorityStyles: Record<Priority, { label: string; className: string }> = {
  high: { label: 'High', className: 'bg-peach text-plum' },
  medium: { label: 'Medium', className: 'bg-butter text-plum' },
  low: { label: 'Low', className: 'bg-mint text-plum' },
}

function toDatetimeLocalValue(iso: string | null | undefined): string {
  if (!iso) return ''
  const parsed = new Date(iso)
  if (Number.isNaN(parsed.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(parsed.getDate())}T${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`
}

export function PriorityBadge({ priority }: { priority: Priority }) {
  const p = priorityStyles[priority]
  return <span className={cn('rounded-full px-2.5 py-1 font-rounded text-xs', p.className)}>{p.label} priority</span>
}

export function TaskCard({ task, compact = false }: { task: Task; compact?: boolean }) {
  const { toggleTask, editTask, removeTask } = useMoki()
  const checkboxId = `task-${task.id}`

  const [editing, setEditing] = useState(false)
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [title, setTitle] = useState(task.title)
  const [priority, setPriority] = useState<Priority>(task.priority)
  const [duration, setDuration] = useState<number>(task.durationMinutes ?? 60)
  const [deadlineLocal, setDeadlineLocal] = useState<string>(() =>
    toDatetimeLocalValue(task.deadline ?? task.start),
  )
  const [note, setNote] = useState(task.note ?? '')
  const [saving, setSaving] = useState(false)
  const [editError, setEditError] = useState<string | null>(null)

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault()
    if (!title.trim() || saving) return
    setSaving(true)
    setEditError(null)
    try {
      const nextIso = deadlineLocal ? new Date(deadlineLocal).toISOString() : undefined
      let nextStart: string | null | undefined
      let nextEnd: string | null | undefined
      let nextDeadline: string | null | undefined
      if (task.taskType === 'fixed' && nextIso) {
        const sDate = new Date(nextIso)
        const eDate = new Date(sDate.getTime() + Math.max(5, duration) * 60_000)
        nextStart = sDate.toISOString()
        nextEnd = eDate.toISOString()
      } else if (nextIso) {
        nextDeadline = nextIso
      }
      await editTask(task.id, {
        title: title.trim(),
        priority,
        durationMinutes: Math.max(5, Math.min(720, Number(duration) || 60)),
        deadline: nextDeadline,
        start: nextStart,
        end: nextEnd,
        note: note.trim() || null,
      })
      setEditing(false)
    } catch (err) {
      setEditError(err instanceof Error ? err.message : 'Unable to save task updates.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className={cn(
        'group rounded-3xl border border-border bg-white p-4 transition-all duration-300 hover:shadow-soft',
        task.done && 'bg-[#fbf8f3]',
      )}
    >
      <div className="flex items-start gap-4">
        <div className="relative mt-0.5">
          <input
            id={checkboxId}
            type="checkbox"
            checked={task.done}
            onChange={() => toggleTask(task.id)}
            className="peer absolute inset-0 size-6 cursor-pointer opacity-0"
          />
          <span
            aria-hidden="true"
            className={cn(
              'flex size-6 items-center justify-center rounded-full border-2 transition-all peer-focus-visible:ring-4 peer-focus-visible:ring-lavender',
              task.done ? 'scale-110 border-plum bg-plum' : 'border-plum/25 group-hover:border-plum/50',
            )}
          >
            <Check className={cn('size-3.5 text-ivory transition-transform', task.done ? 'scale-100' : 'scale-0')} strokeWidth={3} />
          </span>
        </div>

        <div className="min-w-0 flex-1">
          <label
            htmlFor={checkboxId}
            className={cn(
              'block cursor-pointer font-medium leading-snug text-plum transition-colors',
              task.done && 'text-plum-soft line-through decoration-plum/30',
            )}
          >
            {task.title}
          </label>
          {!compact && task.note && <p className="mt-1 text-sm text-plum-soft">{task.note}</p>}
          {!compact && task.needsReviewReason && (
            <p className="mt-2 inline-flex items-center gap-1.5 rounded-xl bg-butter/70 px-2.5 py-1 text-xs font-medium text-plum">
              <AlertTriangle className="size-3.5 shrink-0 text-amber-700" aria-hidden="true" />
              Review needed: {task.needsReviewReason}
            </p>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <PriorityBadge priority={task.priority} />
            <span className="inline-flex items-center gap-1 font-rounded text-xs text-plum-soft">
              <Clock className="size-3.5" aria-hidden="true" />
              {task.due}
            </span>
            <AgentPill id={task.agent} />
            {task.manualEdited && (
              <span className="rounded-full bg-ivory px-2 py-0.5 font-rounded text-[11px] text-plum-soft border border-border">
                Edited
              </span>
            )}
          </div>
        </div>

        {!compact && (
          <div className="flex shrink-0 items-center gap-1">
            {confirmingDelete ? (
              <div className="flex items-center gap-1.5 rounded-full border border-destructive/30 bg-peach/40 px-2.5 py-1">
                <span className="font-rounded text-[11px] font-medium text-plum">Delete?</span>
                <button
                  type="button"
                  onClick={() => {
                    setConfirmingDelete(false)
                    removeTask(task.id)
                  }}
                  className="rounded-full bg-plum px-2 py-0.5 text-[11px] font-semibold text-ivory"
                >
                  Yes
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmingDelete(false)}
                  className="rounded-full px-1.5 py-0.5 text-[11px] font-medium text-plum-soft hover:text-plum"
                >
                  No
                </button>
              </div>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setTitle(task.title)
                    setPriority(task.priority)
                    setDuration(task.durationMinutes ?? 60)
                    setDeadlineLocal(toDatetimeLocalValue(task.deadline ?? task.start))
                    setNote(task.note ?? '')
                    setEditError(null)
                    setEditing((v) => !v)
                  }}
                  className="rounded-full p-2 text-plum-soft opacity-70 transition-all hover:bg-lavender/50 hover:text-plum focus-visible:opacity-100 group-hover:opacity-100"
                  aria-label={`Edit ${task.title}`}
                >
                  <Pencil className="size-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmingDelete(true)}
                  className="rounded-full p-2 text-plum-soft opacity-70 transition-all hover:bg-peach/50 hover:text-plum focus-visible:opacity-100 group-hover:opacity-100"
                  aria-label={`Delete ${task.title}`}
                >
                  <Trash2 className="size-4" />
                </button>
              </>
            )}
          </div>
        )}
      </div>

      {!compact && editing && (
        <form onSubmit={handleSaveEdit} className="mt-4 space-y-3 border-t border-border pt-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-plum">Title</label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                className="w-full rounded-xl border border-input bg-ivory px-3 py-2 text-sm text-plum focus:outline-none focus:ring-2 focus:ring-lavender"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-plum">
                {task.taskType === 'fixed' ? 'Scheduled start' : 'Deadline'}
              </label>
              <input
                type="datetime-local"
                value={deadlineLocal}
                onChange={(e) => setDeadlineLocal(e.target.value)}
                className="w-full rounded-xl border border-input bg-ivory px-3 py-2 text-sm text-plum focus:outline-none focus:ring-2 focus:ring-lavender"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-plum">Priority</label>
              <select
                value={priority}
                onChange={(e) => setPriority(e.target.value as Priority)}
                className="w-full rounded-xl border border-input bg-ivory px-3 py-2 text-sm text-plum"
              >
                <option value="high">High (P0)</option>
                <option value="medium">Medium (P1)</option>
                <option value="low">Low (P2)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-plum">Duration (minutes)</label>
              <input
                type="number"
                min={5}
                max={720}
                step={5}
                value={duration}
                onChange={(e) => setDuration(Number(e.target.value))}
                className="w-full rounded-xl border border-input bg-ivory px-3 py-2 text-sm text-plum focus:outline-none focus:ring-2 focus:ring-lavender"
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-plum">Note</label>
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Optional context or sub-details"
              className="w-full rounded-xl border border-input bg-ivory px-3 py-2 text-sm text-plum focus:outline-none focus:ring-2 focus:ring-lavender"
            />
          </div>
          {editError && (
            <p className="rounded-xl border border-destructive/30 bg-peach/40 px-3 py-2 text-xs text-plum">
              {editError}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="inline-flex items-center gap-1 rounded-full border border-border bg-ivory px-4 py-1.5 text-xs font-medium text-plum hover:bg-muted"
            >
              <X className="size-3.5" aria-hidden="true" /> Cancel
            </button>
            <button
              type="submit"
              disabled={!title.trim() || saving}
              className="inline-flex items-center gap-1 rounded-full bg-plum px-4 py-1.5 text-xs font-semibold text-ivory disabled:opacity-50"
            >
              <Check className="size-3.5" aria-hidden="true" />
              {saving ? 'Saving…' : 'Save changes'}
            </button>
          </div>
        </form>
      )}
    </div>
  )
}
