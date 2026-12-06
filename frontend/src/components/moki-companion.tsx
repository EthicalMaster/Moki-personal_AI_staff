'use client'

import type { ReactNode } from 'react'
import { Check, HelpCircle, PenLine, Sparkles } from 'lucide-react'
import { cn } from '@/lib/utils'

export type MokiExpression =
  | 'idle'
  | 'waving'
  | 'asking'
  | 'listening'
  | 'thinking'
  | 'writing'
  | 'applied'
  | 'oops'
  | 'celebrating'

export type MokiCustomisationSlots = {
  hat?: ReactNode
  outfit?: ReactNode
  accessory?: ReactNode
}

type MokiCompanionProps = {
  expression?: MokiExpression
  size?: 'sm' | 'md' | 'lg'
  label?: string
  className?: string
  customisationSlots?: MokiCustomisationSlots
}

const SIZE_CLASSES: Record<NonNullable<MokiCompanionProps['size']>, string> = {
  sm: 'size-20',
  md: 'size-32',
  lg: 'size-44',
}

export function MokiCompanion({
  expression = 'idle',
  size = 'md',
  label,
  className,
  customisationSlots,
}: MokiCompanionProps) {
  const isAsking = expression === 'asking'
  const isListening = expression === 'listening'
  const isWriting = expression === 'writing' || expression === 'thinking'
  const isApplied = expression === 'applied'
  const isCelebrating = expression === 'celebrating'
  const isOops = expression === 'oops'

  const figureMotionClass =
    expression === 'celebrating'
      ? 'motion-safe:animate-[moki-celebrate_1.3s_ease-in-out_infinite]'
      : expression === 'asking'
        ? 'motion-safe:animate-[moki-ask_2.6s_ease-in-out_infinite]'
        : expression === 'writing' || expression === 'thinking'
          ? 'motion-safe:animate-[moki-write_1.15s_ease-in-out_infinite]'
          : expression === 'oops'
            ? 'motion-safe:animate-[moki-oops_1.5s_ease-in-out_infinite]'
            : 'motion-safe:animate-moki-breathe'

  return (
    <div
      data-moki-companion="true"
      data-moki-expression={expression}
      className={cn('relative inline-flex flex-col items-center justify-center select-none', className)}
    >
      <div
        className={cn(
          'relative flex items-center justify-center transition-transform duration-300',
          SIZE_CLASSES[size],
          isListening && 'scale-[1.04] -rotate-2',
          isApplied && 'scale-[1.05]',
        )}
      >
        {/* Synchronized floor shadow */}
        <span
          aria-hidden="true"
          className={cn(
            'pointer-events-none absolute bottom-1 h-3 rounded-full bg-plum/15 blur-[3px] transition-all duration-300',
            isCelebrating ? 'w-[54%] opacity-60' : 'w-[68%] opacity-85',
          )}
        />

        {/* Animated real 3D clay Moki cutout */}
        <div
          className={cn('relative size-full origin-bottom', figureMotionClass)}
          data-moki-layer="rig-root"
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/images/moki-figure.png"
            alt={label ?? `Moki mascot (${expression})`}
            className="size-full object-contain drop-shadow-[0_10px_18px_rgba(48,36,61,0.14)]"
            draggable={false}
          />

          {/* Future modular customization overlay slots */}
          {customisationSlots?.outfit && (
            <div data-moki-layer="outfit-slot" className="pointer-events-none absolute inset-0">
              {customisationSlots.outfit}
            </div>
          )}
          {customisationSlots?.hat && (
            <div data-moki-layer="hat-slot" className="pointer-events-none absolute inset-x-0 top-0">
              {customisationSlots.hat}
            </div>
          )}
          {customisationSlots?.accessory && (
            <div data-moki-layer="accessory-slot" className="pointer-events-none absolute inset-0">
              {customisationSlots.accessory}
            </div>
          )}
        </div>

        {/* Expressive state signifiers tied cleanly to real events */}
        {isAsking && size !== 'sm' && (
          <span
            aria-hidden="true"
            className="absolute right-1 top-2 flex size-8 items-center justify-center rounded-full border-2 border-plum bg-butter text-plum shadow-soft motion-safe:animate-bounce"
            style={{ animationDuration: '2s' }}
          >
            <HelpCircle className="size-4.5" />
          </span>
        )}

        {isListening && size !== 'sm' && (
          <span
            aria-hidden="true"
            className="absolute right-0 top-3 inline-flex items-center gap-1 rounded-full border border-lavender bg-white px-2.5 py-1 shadow-soft"
          >
            <span className="size-1.5 rounded-full bg-plum motion-safe:animate-pulse" />
            <span className="size-1.5 rounded-full bg-plum/70 motion-safe:animate-pulse" style={{ animationDelay: '150ms' }} />
            <span className="size-1.5 rounded-full bg-plum/50 motion-safe:animate-pulse" style={{ animationDelay: '300ms' }} />
          </span>
        )}

        {isWriting && size !== 'sm' && (
          <span
            aria-hidden="true"
            className="absolute right-0 top-2 flex size-8 items-center justify-center rounded-full border border-lavender bg-white text-plum shadow-soft motion-safe:animate-pulse"
          >
            <PenLine className="size-4" />
          </span>
        )}

        {isApplied && size !== 'sm' && (
          <span
            aria-hidden="true"
            className="absolute right-1 top-2 flex size-8 items-center justify-center rounded-full border-2 border-white bg-mint text-plum shadow-soft animate-pop-in"
          >
            <Check className="size-4" />
          </span>
        )}

        {isOops && size !== 'sm' && (
          <span
            aria-hidden="true"
            className="absolute right-1 top-2 flex size-8 items-center justify-center rounded-full border-2 border-white bg-peach text-plum shadow-soft animate-pop-in font-rounded text-sm font-bold"
          >
            !
          </span>
        )}

        {isCelebrating && size !== 'sm' && (
          <>
            <span
              aria-hidden="true"
              className="absolute -left-1 top-4 flex size-7 items-center justify-center rounded-full bg-butter text-plum shadow-soft motion-safe:animate-bounce"
            >
              <Sparkles className="size-3.5" />
            </span>
            <span
              aria-hidden="true"
              className="absolute right-0 top-3 size-3 rounded-full bg-mint shadow-soft motion-safe:animate-ping"
              style={{ animationDuration: '2s' }}
            />
            <span
              aria-hidden="true"
              className="absolute left-3 top-0 size-2.5 rounded-full bg-peach"
            />
          </>
        )}
      </div>
    </div>
  )
}
