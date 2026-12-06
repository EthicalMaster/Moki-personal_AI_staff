'use client'

import { useId, type ReactNode } from 'react'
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
  const uid = useId().replace(/:/g, '')
  const bodyGradId = `moki-body-${uid}`
  const limbGradId = `moki-limb-${uid}`
  const leafGradId = `moki-leaf-${uid}`
  const eyeGradId = `moki-eye-${uid}`
  const clipGradId = `moki-clip-${uid}`

  const isAsking = expression === 'asking'
  const isWaving = expression === 'waving'
  const isListening = expression === 'listening'
  const isWriting = expression === 'writing' || expression === 'thinking'
  const isApplied = expression === 'applied'
  const isCelebrating = expression === 'celebrating'
  const isOops = expression === 'oops'

  const rigMotionClass = isCelebrating
    ? 'motion-safe:animate-moki-celebrate'
    : isAsking
      ? 'motion-safe:animate-moki-ask'
      : isOops
        ? 'motion-safe:animate-moki-oops'
        : isWaving
          ? 'motion-safe:animate-[moki-wave_1.15s_ease-in-out_infinite]'
          : 'motion-safe:animate-moki-breathe'

  const leafMotionClass =
    isWaving || isCelebrating || isListening || isApplied
      ? 'motion-safe:animate-moki-leaf-perk'
      : 'motion-safe:animate-moki-leaf-sway'

  const leftArmMotionClass = isWaving
    ? 'motion-safe:animate-moki-arm-wave'
    : isCelebrating
      ? 'motion-safe:animate-moki-arm-cheer'
      : 'motion-safe:animate-moki-arm-idle'

  const faceShift = isAsking || isListening
    ? 'translate(-2px, -1px)'
    : isWriting
      ? 'translate(3px, 2px)'
      : 'translate(0px, 0px)'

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
          isListening && 'scale-[1.04]',
          isApplied && 'scale-[1.05]',
        )}
      >
        {/* Ground contact shadow synced with vertical hop */}
        <span
          aria-hidden="true"
          className={cn(
            'pointer-events-none absolute bottom-1 h-2.5 rounded-full bg-plum/15 blur-[3px] transition-all duration-300',
            isCelebrating ? 'w-[52%] opacity-55' : 'w-[66%] opacity-80',
          )}
        />

        {/* Articulated Clay SVG Character Rig */}
        <div
          className={cn('relative size-full origin-bottom', rigMotionClass)}
          data-moki-layer="rig-root"
        >
          <svg
            viewBox="0 0 180 180"
            className="size-full overflow-visible drop-shadow-[0_10px_18px_rgba(48,36,61,0.14)]"
            role="img"
            aria-label={label ?? `Moki mascot (${expression})`}
          >
            <defs>
              <radialGradient id={bodyGradId} cx="38%" cy="32%" r="70%">
                <stop offset="0%" stopColor="#ECE3FF" />
                <stop offset="52%" stopColor="#CAB7F6" />
                <stop offset="100%" stopColor="#A68CD9" />
              </radialGradient>
              <radialGradient id={limbGradId} cx="35%" cy="30%" r="72%">
                <stop offset="0%" stopColor="#DECFFF" />
                <stop offset="100%" stopColor="#A388D8" />
              </radialGradient>
              <radialGradient id={leafGradId} cx="35%" cy="28%" r="75%">
                <stop offset="0%" stopColor="#FFF5BE" />
                <stop offset="55%" stopColor="#F6D972" />
                <stop offset="100%" stopColor="#DDB747" />
              </radialGradient>
              <radialGradient id={eyeGradId} cx="35%" cy="30%" r="70%">
                <stop offset="0%" stopColor="#523E66" />
                <stop offset="100%" stopColor="#261B33" />
              </radialGradient>
              <linearGradient id={clipGradId} x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stopColor="#EAC195" />
                <stop offset="100%" stopColor="#C98E5C" />
              </linearGradient>
            </defs>

            {/* Independent Golden Clay Sprout Leaves */}
            <g data-moki-feature="sprout">
              <path
                d="M90 50 Q90 40 90 34"
                stroke="#DDB747"
                strokeWidth="5.5"
                strokeLinecap="round"
                fill="none"
              />
              <g
                className={leafMotionClass}
                style={{ transformOrigin: '90px 38px', transformBox: 'view-box' }}
              >
                <path
                  d="M90 36 C82 22 65 20 67 33 C69 42 82 41 90 37 Z"
                  fill={`url(#${leafGradId})`}
                  stroke="#C9A238"
                  strokeWidth="1.2"
                />
                <path
                  d="M72 31 Q80 31 87 35"
                  stroke="#FFF7D6"
                  strokeWidth="1.4"
                  strokeLinecap="round"
                  fill="none"
                  opacity="0.7"
                />
              </g>
              <g
                className={leafMotionClass}
                style={{
                  transformOrigin: '90px 38px',
                  transformBox: 'view-box',
                  animationDelay: '180ms',
                }}
              >
                <path
                  d="M90 36 C95 19 114 17 112 31 C110 41 97 41 90 37 Z"
                  fill={`url(#${leafGradId})`}
                  stroke="#C9A238"
                  strokeWidth="1.2"
                />
                <path
                  d="M93 34 Q101 29 107 28"
                  stroke="#FFF7D6"
                  strokeWidth="1.4"
                  strokeLinecap="round"
                  fill="none"
                  opacity="0.7"
                />
              </g>
            </g>

            {/* Grounded Clay Feet with independent hop */}
            <g data-moki-feature="feet">
              <ellipse
                cx="68"
                cy="151"
                rx="13.5"
                ry="8.5"
                fill={`url(#${limbGradId})`}
                className={isCelebrating ? 'motion-safe:animate-moki-foot-hop' : undefined}
              />
              <ellipse
                cx="111"
                cy="151"
                rx="13.5"
                ry="8.5"
                fill={`url(#${limbGradId})`}
                className={isCelebrating ? 'motion-safe:animate-moki-foot-hop' : undefined}
                style={isCelebrating ? { animationDelay: '220ms' } : undefined}
              />
            </g>

            {/* Articulated Left Arm (independent shoulder wave / cheer / shrug) */}
            <g
              data-moki-feature="left-arm"
              className={leftArmMotionClass}
              style={{
                transformOrigin: '48px 104px',
                transformBox: 'view-box',
                transform: isAsking ? 'rotate(-24deg)' : undefined,
              }}
            >
              <path
                d="M49 97 C36 104 28 122 33 132 C37 138 45 135 49 126 C52 117 53 106 49 97 Z"
                fill={`url(#${limbGradId})`}
              />
              <ellipse cx="38" cy="127" rx="3.2" ry="4.5" fill="#EFE8FF" opacity="0.4" />
            </g>

            {/* Wave motion sparkles beside raised paw */}
            {isWaving && (
              <g aria-hidden="true" stroke="#30243D" strokeWidth="2.2" strokeLinecap="round" opacity="0.65">
                <path d="M16 74 Q12 66 18 59" fill="none" />
                <path d="M23 68 Q20 62 24 57" fill="none" />
              </g>
            )}

            {/* Main 3D-shaded Clay Torso / Head */}
            <g data-moki-feature="body">
              <path
                d="M90 47 C119 47 138 72 138 107 C138 139 119 152 90 152 C61 152 42 139 42 107 C42 72 61 47 90 47 Z"
                fill={`url(#${bodyGradId})`}
              />
              {/* Soft clay specular highlight */}
              <ellipse
                cx="70"
                cy="66"
                rx="18"
                ry="10"
                transform="rotate(-20 70 66)"
                fill="#FFFFFF"
                opacity="0.28"
              />
            </g>

            {/* Articulated Facial Features (Eyes, Blink, Blush, Mouth) */}
            <g
              data-moki-feature="face"
              style={{
                transform: faceShift,
                transition: 'transform 260ms cubic-bezier(0.22, 1, 0.36, 1)',
              }}
            >
              {/* Soft Rosy Cheek Blush */}
              <ellipse
                cx="59"
                cy="88"
                rx="7"
                ry="4"
                fill="#FFABA0"
                className={
                  isWaving || isCelebrating || isApplied
                    ? 'motion-safe:animate-moki-cheek-glow'
                    : undefined
                }
                opacity={isWaving || isCelebrating || isApplied ? 0.78 : 0.42}
              />
              <ellipse
                cx="119"
                cy="88"
                rx="7"
                ry="4"
                fill="#FFABA0"
                className={
                  isWaving || isCelebrating || isApplied
                    ? 'motion-safe:animate-moki-cheek-glow'
                    : undefined
                }
                opacity={isWaving || isCelebrating || isApplied ? 0.78 : 0.42}
              />

              {/* Left & Right Eyes (aligned cleanly with acc:glasses cx=71,107 cy=79) */}
              {isWaving || isCelebrating ? (
                <>
                  <path
                    d="M64 81 Q71 73 78 81"
                    fill="none"
                    stroke="#2E213D"
                    strokeWidth="3.4"
                    strokeLinecap="round"
                  />
                  <path
                    d="M100 81 Q107 73 114 81"
                    fill="none"
                    stroke="#2E213D"
                    strokeWidth="3.4"
                    strokeLinecap="round"
                  />
                </>
              ) : isOops ? (
                <>
                  <path
                    d="M66 75 L74 79 L66 83"
                    fill="none"
                    stroke="#2E213D"
                    strokeWidth="3"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                  <path
                    d="M112 75 L104 79 L112 83"
                    fill="none"
                    stroke="#2E213D"
                    strokeWidth="3"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </>
              ) : (
                <>
                  {/* Left eye with natural blink */}
                  <g
                    className="motion-safe:animate-moki-blink"
                    style={{ transformOrigin: '71px 79px', transformBox: 'view-box' }}
                  >
                    <circle cx="71" cy="79" r="5.6" fill={`url(#${eyeGradId})`} />
                    <circle cx="69" cy="77" r="1.9" fill="#FFFFFF" opacity="0.9" />
                    <circle cx="72.5" cy="80.5" r="0.9" fill="#FFFFFF" opacity="0.55" />
                  </g>

                  {/* Right eye: playful wink when 'applied', otherwise blinks in sync */}
                  {isApplied ? (
                    <path
                      d="M101 80 Q107 74 113 80"
                      fill="none"
                      stroke="#2E213D"
                      strokeWidth="3.2"
                      strokeLinecap="round"
                    />
                  ) : (
                    <g
                      className="motion-safe:animate-moki-blink"
                      style={{ transformOrigin: '107px 79px', transformBox: 'view-box' }}
                    >
                      <circle cx="107" cy="79" r="5.6" fill={`url(#${eyeGradId})`} />
                      <circle cx="105" cy="77" r="1.9" fill="#FFFFFF" opacity="0.9" />
                      <circle cx="108.5" cy="80.5" r="0.9" fill="#FFFFFF" opacity="0.55" />
                    </g>
                  )}
                </>
              )}

              {/* Expressive Mouth */}
              {isWaving || isCelebrating ? (
                <g
                  className={isWaving ? 'motion-safe:animate-moki-mouth-talk' : undefined}
                  style={{ transformOrigin: '90px 88px', transformBox: 'view-box' }}
                >
                  <path
                    d="M82 86 Q90 98 98 86 Z"
                    fill="#3A284C"
                    stroke="#2E213D"
                    strokeWidth="1.5"
                    strokeLinejoin="round"
                  />
                  <path d="M85.5 91 Q90 95 94.5 91 Q90 89.5 85.5 91 Z" fill="#FF9494" />
                </g>
              ) : isAsking ? (
                <ellipse
                  cx="90"
                  cy="90"
                  rx="3.4"
                  ry="4"
                  fill="#4B375F"
                />
              ) : isOops ? (
                <path
                  d="M81 90 Q85.5 86 90 90 Q94.5 94 99 90"
                  fill="none"
                  stroke="#3A284C"
                  strokeWidth="2.8"
                  strokeLinecap="round"
                />
              ) : isWriting ? (
                <path
                  d="M84 89 Q88.5 93 92.5 89 Q96 92 98 88"
                  fill="none"
                  stroke="#3A284C"
                  strokeWidth="2.6"
                  strokeLinecap="round"
                />
              ) : (
                <path
                  d="M81.5 87 Q90 94 98.5 87"
                  fill="none"
                  stroke="#3A284C"
                  strokeWidth="3.1"
                  strokeLinecap="round"
                />
              )}
            </g>

            {/* Right Arm + Wooden Clipboard & Pencil (independent scribble / bob) */}
            <g
              data-moki-feature="clipboard-arm"
              className={isWriting ? 'motion-safe:animate-moki-pencil-scribble' : undefined}
              style={{ transformOrigin: '132px 108px', transformBox: 'view-box' }}
            >
              {/* Clipboard shadow & board */}
              <g transform="translate(115 96) rotate(-18)">
                <rect
                  x="0"
                  y="6"
                  width="30"
                  height="38"
                  rx="5"
                  fill={`url(#${clipGradId})`}
                  stroke="#A87043"
                  strokeWidth="1.4"
                />
                {/* Paper sheet */}
                <rect x="4" y="11" width="22" height="29" rx="2.5" fill="#FFFDF8" />
                {/* Clipboard silver clasp */}
                <rect x="10" y="3" width="10" height="7" rx="2.5" fill="#D5D0DF" stroke="#8C839B" strokeWidth="1" />
                {/* Checklist lines */}
                <line x1="8" y1="18" x2="21" y2="18" stroke="#6E5D82" strokeWidth="1.8" strokeLinecap="round" />
                <line x1="8" y1="24" x2="22" y2="24" stroke="#6E5D82" strokeWidth="1.8" strokeLinecap="round" />
                <line x1="8" y1="30" x2="18" y2="30" stroke="#6E5D82" strokeWidth="1.8" strokeLinecap="round" />
                {/* Tactile wooden pencil */}
                <g transform="translate(21 10) rotate(12)">
                  <rect x="0" y="0" width="4.4" height="19" rx="1.6" fill="#F5C97B" stroke="#B6833A" strokeWidth="0.9" />
                  <rect x="0" y="0" width="4.4" height="3.2" rx="1" fill="#F4A5A5" />
                  <polygon points="0,19 4.4,19 2.2,23.5" fill="#3B2A48" />
                </g>
              </g>

              {/* Right clay arm hugging clipboard */}
              <path
                d="M131 99 C143 105 151 119 144 127 C139 133 130 129 127 121 C124 114 126 105 131 99 Z"
                fill={`url(#${limbGradId})`}
              />
            </g>
          </svg>

          {/* Modular Wardrobe & Accessory Overlay Slots */}
          {customisationSlots?.outfit && (
            <div data-moki-layer="outfit-slot" className="pointer-events-none absolute inset-0">
              {customisationSlots.outfit}
            </div>
          )}
          {customisationSlots?.hat && (
            <div data-moki-layer="hat-slot" className="pointer-events-none absolute inset-0">
              {customisationSlots.hat}
            </div>
          )}
          {customisationSlots?.accessory && (
            <div data-moki-layer="accessory-slot" className="pointer-events-none absolute inset-0">
              {customisationSlots.accessory}
            </div>
          )}
        </div>

        {/* Expressive state badges */}
        {isWaving && (
          <span
            aria-hidden="true"
            className="absolute -right-2 top-0 rounded-full border-2 border-plum bg-butter px-3 py-1 font-rounded text-xs font-bold text-plum shadow-soft animate-pop-in"
          >
            Hiii!
          </span>
        )}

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
