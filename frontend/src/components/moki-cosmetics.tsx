'use client'

import type { MokiCustomisationSlots } from './moki-companion'

export function buildMokiCosmetics(options?: {
  hat?: string | null
  outfit?: string | null
  accessory?: string | null
}): MokiCustomisationSlots {
  const hatId = options?.hat ?? null
  const outfitId = options?.outfit ?? null
  const accId = options?.accessory ?? null

  const hat =
    hatId === 'hat:study_cap' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <path d="M55 56 C62 34 118 34 125 56 Z" fill="#3E4C7A" stroke="#263052" strokeWidth="2" />
        <path d="M48 56 H134 C138 56 140 61 134 62 H48 C44 62 44 56 48 56 Z" fill="#2D395F" />
        <circle cx="90" cy="36" r="4" fill="#FFE7A3" />
      </svg>
    ) : hatId === 'hat:santa' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <path d="M56 58 C64 28 104 20 124 44 L118 58 Z" fill="#C94A4A" stroke="#992F2F" strokeWidth="2" />
        <rect x="52" y="52" width="76" height="12" rx="6" fill="#FFF9F2" stroke="#E5DDD3" strokeWidth="1.5" />
        <circle cx="127" cy="45" r="7" fill="#FFF9F2" stroke="#E5DDD3" strokeWidth="1.5" />
      </svg>
    ) : hatId === 'hat:crown' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <path
          d="M62 56 L66 36 L80 46 L90 30 L100 46 L114 36 L118 56 Z"
          fill="#F6C945"
          stroke="#B88719"
          strokeWidth="2"
          strokeLinejoin="round"
        />
        <circle cx="90" cy="48" r="3" fill="#E0704F" />
      </svg>
    ) : undefined

  const outfit =
    outfitId === 'outfit:cozy_scarf' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <path
          d="M52 104 C68 118 112 118 128 104 C131 114 126 122 118 123 C102 127 78 127 62 123 C54 122 49 114 52 104 Z"
          fill="#7A5BA6"
          stroke="#573D7D"
          strokeWidth="2"
        />
        <rect x="96" y="114" width="14" height="24" rx="5" fill="#8C6DB9" stroke="#573D7D" strokeWidth="1.8" />
        <line x1="99" y1="122" x2="107" y2="122" stroke="#FFE7A3" strokeWidth="2" strokeLinecap="round" />
      </svg>
    ) : outfitId === 'outfit:hoodie' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <path
          d="M48 108 C65 123 115 123 132 108 L136 132 C115 142 65 142 44 132 Z"
          fill="#75B994"
          fillOpacity="0.92"
          stroke="#498465"
          strokeWidth="2"
        />
        <line x1="82" y1="118" x2="82" y2="133" stroke="#FFF9F2" strokeWidth="2.4" strokeLinecap="round" />
        <line x1="98" y1="118" x2="98" y2="133" stroke="#FFF9F2" strokeWidth="2.4" strokeLinecap="round" />
      </svg>
    ) : undefined

  const accessory =
    accId === 'acc:glasses' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <circle cx="71" cy="79" r="10.5" fill="none" stroke="#30243D" strokeWidth="2.6" />
        <circle cx="107" cy="79" r="10.5" fill="none" stroke="#30243D" strokeWidth="2.6" />
        <path d="M81.5 79 Q89 76 96.5 79" fill="none" stroke="#30243D" strokeWidth="2.4" />
      </svg>
    ) : accId === 'acc:headphones' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <path d="M40 84 C40 48 140 48 140 84" fill="none" stroke="#30243D" strokeWidth="4.5" strokeLinecap="round" />
        <rect x="31" y="74" width="14" height="26" rx="7" fill="#9FD8BB" stroke="#30243D" strokeWidth="2" />
        <rect x="135" y="74" width="14" height="26" rx="7" fill="#9FD8BB" stroke="#30243D" strokeWidth="2" />
      </svg>
    ) : accId === 'acc:diya_pin' ? (
      <svg viewBox="0 0 180 180" className="size-full overflow-visible" aria-hidden="true">
        <g transform="translate(56 108)">
          <path d="M2 10 Q10 18 18 10 Z" fill="#C7672B" stroke="#6E3310" strokeWidth="1.2" />
          <path d="M10 1 Q14 6 10 10 Q6 6 10 1 Z" fill="#FFD35A" />
        </g>
      </svg>
    ) : undefined

  return { hat, outfit, accessory }
}
