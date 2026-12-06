'use client'

import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Bell,
  CalendarClock,
  Check,
  CheckCheck,
  CheckCircle2,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import type { NotificationItem, NotificationType } from '@/workflow/types'
import { useMoki, type View } from './moki-store'

function notificationTargetView(item: NotificationItem): View | null {
  if (item.related_run_id) return 'chat'
  if (item.type === 'schedule_updated' || item.type === 'approval_required') return 'schedule'
  if (item.type === 'task_created' || item.type === 'task_completed') return 'tasks'
  return null
}

function notificationIcon(type: NotificationType) {
  switch (type) {
    case 'approval_required':
    case 'schedule_updated':
      return CalendarClock
    case 'task_created':
    case 'task_completed':
      return CheckCircle2
    case 'agent_failed':
    case 'orchestration_failed':
      return AlertCircle
    default:
      return Sparkles
  }
}

function formatNotifTime(iso: string): string {
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return 'Just now'
  const diffSec = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000))
  if (diffSec < 60) return 'Just now'
  const diffMin = Math.floor(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) return `${diffHr}h ago`
  return dt.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

export function NotificationBell({ align = 'right' }: { align?: 'left' | 'right' }) {
  const {
    notifications,
    unreadCount,
    notificationsLoading,
    notificationsError,
    refreshNotifications,
    markNotificationAsRead,
    markAllNotificationsAsRead,
    removeNotification,
    setView,
  } = useMoki()
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false)
    }
    function onClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('mousedown', onClickOutside)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('mousedown', onClickOutside)
    }
  }, [open])

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => {
          const next = !open
          setOpen(next)
          if (next) void refreshNotifications()
        }}
        aria-label={
          unreadCount > 0
            ? `Notifications (${unreadCount} unread)`
            : 'Notifications'
        }
        aria-expanded={open}
        aria-haspopup="dialog"
        className="relative inline-flex size-10 items-center justify-center rounded-full border border-border bg-white text-plum shadow-soft transition-all hover:bg-muted"
      >
        <Bell className="size-4.5" aria-hidden="true" />
        {unreadCount > 0 && (
          <span
            aria-label={`${unreadCount} unread`}
            className="absolute -right-1 -top-1 flex min-w-5 items-center justify-center rounded-full bg-[#e0704f] px-1.5 py-0.5 font-rounded text-[10px] font-bold leading-none text-white ring-2 ring-ivory animate-pop-in"
          >
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Notifications"
          className={cn(
            'fixed inset-x-4 top-16 z-50 animate-pop-in overflow-hidden rounded-3xl border border-border bg-white shadow-lift sm:absolute sm:inset-x-auto sm:top-12 sm:w-[22rem]',
            align === 'right' ? 'sm:right-0' : 'sm:left-0',
          )}
        >
          <div className="flex items-center justify-between border-b border-border bg-ivory/60 px-4 py-3">
            <div>
              <h2 className="font-serif text-base font-medium text-plum">Notifications</h2>
              <p className="text-[11px] text-plum-soft">
                {unreadCount > 0 ? `${unreadCount} unread` : 'All caught up'}
              </p>
            </div>
            {unreadCount > 0 && (
              <button
                type="button"
                onClick={() => void markAllNotificationsAsRead()}
                className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-xs font-medium text-plum shadow-soft transition-colors hover:bg-lavender/50"
              >
                <CheckCheck className="size-3.5" aria-hidden="true" />
                Mark all read
              </button>
            )}
          </div>

          <div className="max-h-96 overflow-y-auto p-2">
            {notificationsLoading && notifications.length === 0 ? (
              <p className="px-3 py-8 text-center text-sm text-plum-soft">
                Loading notifications…
              </p>
            ) : notificationsError ? (
              <div className="m-2 rounded-2xl border border-destructive/30 bg-peach/35 p-3 text-xs text-plum">
                <p className="font-semibold">Unable to load notifications</p>
                <p className="mt-0.5 text-plum/80">{notificationsError}</p>
              </div>
            ) : notifications.length === 0 ? (
              <div className="px-4 py-8 text-center">
                <Bell className="mx-auto size-7 text-plum/25" aria-hidden="true" />
                <p className="mt-2 font-serif text-base text-plum">No notifications yet</p>
                <p className="mt-1 text-xs text-plum-soft">
                  Updates from Moki, Pip, and Sunny will appear here.
                </p>
              </div>
            ) : (
              <ul className="flex flex-col gap-1.5">
                {notifications.map((item) => {
                  const Icon = notificationIcon(item.type)
                  const targetView = notificationTargetView(item)
                  return (
                    <li
                      key={item.id}
                      className={cn(
                        'group rounded-2xl border p-3 transition-colors',
                        item.read
                          ? 'border-transparent bg-ivory/50 text-plum/80'
                          : 'border-lavender-deep/50 bg-lavender/20 text-plum',
                      )}
                    >
                      <div className="flex items-start gap-2.5">
                        <span
                          className={cn(
                            'mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-xl',
                            item.read ? 'bg-muted text-plum-soft' : 'bg-lavender text-plum',
                          )}
                        >
                          <Icon className="size-3.5" aria-hidden="true" />
                        </span>
                        <div className="min-w-0 flex-1">
                          <button
                            type="button"
                            onClick={() => {
                              if (!item.read) void markNotificationAsRead(item.id)
                              if (targetView) {
                                setView(targetView)
                                setOpen(false)
                              }
                            }}
                            className="block w-full text-left"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="truncate text-xs font-semibold text-plum">
                                {item.title}
                              </span>
                              {!item.read && (
                                <span
                                  className="size-2 shrink-0 rounded-full bg-[#e0704f]"
                                  aria-label="Unread"
                                />
                              )}
                            </div>
                            <p className="mt-0.5 text-xs leading-relaxed text-plum/85">
                              {item.message}
                            </p>
                            <p className="mt-1 font-rounded text-[10px] text-plum-soft">
                              {formatNotifTime(item.created_at)}
                            </p>
                          </button>
                        </div>

                        <div className="flex shrink-0 flex-col gap-1">
                          {!item.read && (
                            <button
                              type="button"
                              onClick={() => void markNotificationAsRead(item.id)}
                              title="Mark as read"
                              aria-label={`Mark "${item.title}" as read`}
                              className="rounded-full p-1 text-plum-soft hover:bg-white hover:text-plum"
                            >
                              <Check className="size-3.5" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => void removeNotification(item.id)}
                            title="Delete notification"
                            aria-label={`Delete "${item.title}"`}
                            className="rounded-full p-1 text-plum-soft hover:bg-peach/40 hover:text-plum"
                          >
                            <Trash2 className="size-3.5" />
                          </button>
                        </div>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
