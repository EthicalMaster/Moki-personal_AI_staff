'use client'

import { useEffect, useMemo, useState } from 'react'
import {
  Check,
  Coins,
  Eye,
  Flame,
  Lock,
  Palette,
  RotateCcw,
  Shirt,
  Sparkles,
  X,
} from 'lucide-react'
import { MokiCompanion, type MokiExpression } from '@/components/moki-companion'
import { buildMokiCosmetics } from '@/components/moki-cosmetics'
import { cn } from '@/lib/utils'
import { useMoki } from './moki-store'

type StudioTab = 'wardrobe' | 'themes' | 'sage'

const EXPRESSION_TESTS: Array<{ id: MokiExpression; label: string }> = [
  { id: 'waving', label: 'Wave' },
  { id: 'celebrating', label: 'Celebrate' },
  { id: 'writing', label: 'Study' },
  { id: 'idle', label: 'Idle' },
]

export function MokiStudioModal() {
  const {
    mokiStudioOpen,
    setMokiStudioOpen,
    progressionState,
    progressionError,
    previewTheme,
    setPreviewTheme,
    buyCatalogItem,
    equipMokiItems,
    unlockSage,
    setView,
    sendMessage,
  } = useMoki()

  const [tab, setTab] = useState<StudioTab>('wardrobe')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [expression, setExpression] = useState<MokiExpression>('waving')
  const [previewHat, setPreviewHat] = useState<string | null | undefined>(undefined)
  const [previewOutfit, setPreviewOutfit] = useState<string | null | undefined>(undefined)
  const [previewAccessory, setPreviewAccessory] = useState<string | null | undefined>(undefined)

  useEffect(() => {
    if (mokiStudioOpen) {
      setExpression('waving')
    } else {
      setPreviewHat(undefined)
      setPreviewOutfit(undefined)
      setPreviewAccessory(undefined)
      setPreviewTheme(null)
    }
  }, [mokiStudioOpen, setPreviewTheme])

  const prog = progressionState?.progression
  const catalog = progressionState?.catalog ?? []
  const sageReq = progressionState?.sage_requirement

  const effectiveHat = previewHat !== undefined ? previewHat : prog?.equipped_hat ?? null
  const effectiveOutfit = previewOutfit !== undefined ? previewOutfit : prog?.equipped_outfit ?? null
  const effectiveAccessory =
    previewAccessory !== undefined ? previewAccessory : prog?.equipped_accessory ?? null
  const effectiveTheme = previewTheme || prog?.active_theme || 'classic'

  const stageCosmetics = useMemo(
    () =>
      buildMokiCosmetics({
        hat: effectiveHat,
        outfit: effectiveOutfit,
        accessory: effectiveAccessory,
      }),
    [effectiveHat, effectiveOutfit, effectiveAccessory],
  )

  if (!mokiStudioOpen) return null

  const wardrobeItems = catalog.filter((item) => item.kind !== 'theme')
  const themeItems = catalog.filter((item) => item.kind === 'theme')

  const hasActivePreview =
    previewTheme !== null ||
    previewHat !== undefined ||
    previewOutfit !== undefined ||
    previewAccessory !== undefined

  const clearPreviews = () => {
    setPreviewTheme(null)
    setPreviewHat(undefined)
    setPreviewOutfit(undefined)
    setPreviewAccessory(undefined)
  }

  const isEquipped = (itemId: string, kind: string) => {
    if (!prog) return false
    if (kind === 'hat') return prog.equipped_hat === itemId
    if (kind === 'outfit') return prog.equipped_outfit === itemId
    if (kind === 'accessory') return prog.equipped_accessory === itemId
    if (kind === 'theme') return prog.active_theme === itemId.replace('theme:', '')
    return false
  }

  const isPreviewed = (itemId: string, kind: string) => {
    if (kind === 'theme') return previewTheme === itemId.replace('theme:', '')
    if (kind === 'hat') return previewHat === itemId
    if (kind === 'outfit') return previewOutfit === itemId
    if (kind === 'accessory') return previewAccessory === itemId
    return false
  }

  const togglePreview = (itemId: string, kind: string) => {
    if (kind === 'theme') {
      const slug = itemId.replace('theme:', '')
      setPreviewTheme(previewTheme === slug ? null : slug)
      return
    }
    if (kind === 'hat') {
      setPreviewHat((curr) => (curr === itemId ? undefined : itemId))
      return
    }
    if (kind === 'outfit') {
      setPreviewOutfit((curr) => (curr === itemId ? undefined : itemId))
      return
    }
    if (kind === 'accessory') {
      setPreviewAccessory((curr) => (curr === itemId ? undefined : itemId))
    }
  }

  const handleEquipOrToggle = async (itemId: string, kind: string) => {
    if (!prog) return
    setBusyId(itemId)
    const currentlyEquipped = isEquipped(itemId, kind)
    let ok = false
    if (kind === 'theme') {
      ok = await equipMokiItems({ active_theme: itemId.replace('theme:', '') })
      if (ok) setPreviewTheme(null)
    } else if (kind === 'hat') {
      ok = await equipMokiItems({ equipped_hat: currentlyEquipped ? null : itemId })
      if (ok) setPreviewHat(undefined)
    } else if (kind === 'outfit') {
      ok = await equipMokiItems({ equipped_outfit: currentlyEquipped ? null : itemId })
      if (ok) setPreviewOutfit(undefined)
    } else if (kind === 'accessory') {
      ok = await equipMokiItems({ equipped_accessory: currentlyEquipped ? null : itemId })
      if (ok) setPreviewAccessory(undefined)
    }
    setBusyId(null)
    if (ok) setExpression('applied')
  }

  const handleBuy = async (itemId: string, kind: string) => {
    setBusyId(itemId)
    const ok = await buyCatalogItem(itemId)
    setBusyId(null)
    if (ok) {
      if (kind === 'theme') setPreviewTheme(null)
      if (kind === 'hat') setPreviewHat(undefined)
      if (kind === 'outfit') setPreviewOutfit(undefined)
      if (kind === 'accessory') setPreviewAccessory(undefined)
      setExpression('celebrating')
    }
  }

  const handleUnlockSage = async () => {
    setBusyId('sage')
    const ok = await unlockSage()
    setBusyId(null)
    if (ok) setExpression('celebrating')
  }

  const activePreviewNames: string[] = []
  if (previewTheme) {
    const t = catalog.find((c) => c.id === `theme:${previewTheme}`)
    if (t) activePreviewNames.push(`Theme: ${t.name}`)
  }
  for (const pid of [previewHat, previewOutfit, previewAccessory]) {
    if (pid) {
      const found = catalog.find((c) => c.id === pid)
      if (found) activePreviewNames.push(found.name)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Customize your Moki"
    >
      <button
        type="button"
        aria-label="Close Customize Your Moki"
        onClick={() => setMokiStudioOpen(false)}
        className="absolute inset-0 bg-plum/35 backdrop-blur-xs"
      />

      <div
        data-moki-theme={effectiveTheme}
        className="relative z-10 flex max-h-[92dvh] w-full max-w-4xl flex-col overflow-hidden rounded-4xl border border-border bg-ivory text-plum shadow-lift transition-colors duration-300"
      >
        {/* Top Live Stage with Articulated Moki + Expression Tester */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border bg-white/95 px-6 py-5">
          <div className="flex flex-wrap items-center gap-5">
            <div
              data-moki-theme={effectiveTheme}
              className="relative flex size-32 shrink-0 items-center justify-center rounded-3xl border border-lavender bg-ivory shadow-inner transition-colors duration-300"
            >
              <MokiCompanion
                expression={expression}
                size="md"
                customisationSlots={stageCosmetics}
                label="Moki live customization stage"
              />
            </div>

            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 rounded-full bg-butter px-2.5 py-0.5 font-rounded text-xs font-semibold text-plum">
                  Hiii! Welcome to Moki Studio
                </span>
                {hasActivePreview && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-plum/20 bg-lavender px-2.5 py-0.5 font-rounded text-[11px] font-semibold text-plum">
                    <Eye className="size-3" aria-hidden="true" />
                    Preview mode
                  </span>
                )}
              </div>
              <h2 className="mt-1 font-serif text-2xl text-plum">Customize Your Moki</h2>
              <div className="mt-2 flex flex-wrap items-center gap-2 font-rounded text-xs">
                <span className="inline-flex items-center gap-1 rounded-full bg-lavender/70 px-2.5 py-1 font-semibold text-plum">
                  <Coins className="size-3.5" aria-hidden="true" />
                  {prog?.moki_coins ?? 0} Moki Coins
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-peach/70 px-2.5 py-1 font-semibold text-plum">
                  <Flame className="size-3.5" aria-hidden="true" />
                  {prog?.current_streak ?? 0}d streak
                </span>
              </div>

              {/* Expression tester pills */}
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-medium text-plum-soft">Test motion:</span>
                {EXPRESSION_TESTS.map((exp) => (
                  <button
                    key={exp.id}
                    type="button"
                    onClick={() => setExpression(exp.id)}
                    className={cn(
                      'rounded-full px-2.5 py-0.5 font-rounded text-[11px] font-medium transition-colors',
                      expression === exp.id
                        ? 'bg-plum text-ivory'
                        : 'border border-border bg-ivory text-plum-soft hover:text-plum',
                    )}
                  >
                    {exp.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setMokiStudioOpen(false)}
            aria-label="Close studio"
            className="inline-flex size-9 items-center justify-center rounded-full border border-border bg-ivory text-plum-soft hover:text-plum"
          >
            <X className="size-4" />
          </button>
        </div>

        {/* Live Preview Indicator Bar */}
        {hasActivePreview && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-butter/45 px-6 py-2 text-xs text-plum">
            <div className="flex flex-wrap items-center gap-1.5">
              <Eye className="size-3.5 shrink-0" aria-hidden="true" />
              <span className="font-semibold">Live preview:</span>
              <span>{activePreviewNames.join(' · ')}</span>
            </div>
            <button
              type="button"
              onClick={clearPreviews}
              className="inline-flex items-center gap-1 rounded-full border border-plum/20 bg-white px-3 py-1 font-rounded text-[11px] font-semibold text-plum hover:bg-ivory"
            >
              <RotateCcw className="size-3" aria-hidden="true" />
              Reset preview
            </button>
          </div>
        )}

        {/* Section Tabs */}
        <div className="flex items-center gap-2 border-b border-border bg-white/70 px-6 py-3">
          {[
            { id: 'wardrobe' as const, label: 'Wardrobe & Gear', icon: Shirt },
            { id: 'themes' as const, label: 'App Themes', icon: Palette },
            { id: 'sage' as const, label: 'Secret Agent', icon: Sparkles },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 font-rounded text-xs font-semibold transition-colors',
                tab === id
                  ? 'bg-plum text-ivory'
                  : 'bg-ivory text-plum-soft hover:bg-lavender/40 hover:text-plum',
              )}
            >
              <Icon className="size-3.5" aria-hidden="true" />
              {label}
            </button>
          ))}
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-6">
          {progressionError && (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-900">
              {progressionError}
            </div>
          )}

          {tab === 'wardrobe' && (
            <div className="grid gap-3 sm:grid-cols-2">
              {wardrobeItems.map((item) => {
                const equipped = isEquipped(item.id, item.kind)
                const previewing = isPreviewed(item.id, item.kind)
                const canAfford = (prog?.moki_coins ?? 0) >= item.price
                const singleItemSlots = buildMokiCosmetics({
                  hat: item.kind === 'hat' ? item.id : null,
                  outfit: item.kind === 'outfit' ? item.id : null,
                  accessory: item.kind === 'accessory' ? item.id : null,
                })

                return (
                  <div
                    key={item.id}
                    className={cn(
                      'flex flex-col justify-between rounded-3xl border bg-white p-4 shadow-soft transition-all',
                      previewing
                        ? 'border-plum ring-2 ring-butter'
                        : equipped
                          ? 'border-plum ring-2 ring-lavender'
                          : 'border-border',
                    )}
                  >
                    <div className="flex items-start gap-3">
                      {/* Visual item preview on mini Moki */}
                      <div
                        data-moki-theme={effectiveTheme}
                        className="flex size-20 shrink-0 items-center justify-center rounded-2xl border border-border bg-ivory"
                      >
                        <MokiCompanion
                          expression="idle"
                          size="sm"
                          customisationSlots={singleItemSlots}
                          label={`Preview of ${item.name} on Moki`}
                        />
                      </div>

                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="rounded-full bg-ivory px-2.5 py-0.5 font-rounded text-[11px] capitalize text-plum-soft">
                            {item.kind}
                          </span>
                          {!item.owned && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-butter/70 px-2 py-0.5 font-rounded text-[11px] font-semibold text-plum">
                              <Coins className="size-3" aria-hidden="true" />
                              {item.price}
                            </span>
                          )}
                        </div>
                        <h3 className="mt-1.5 font-serif text-lg text-plum">{item.name}</h3>
                        <p className="mt-0.5 text-xs text-plum-soft">{item.description}</p>
                      </div>
                    </div>

                    <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => togglePreview(item.id, item.kind)}
                        className={cn(
                          'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors',
                          previewing
                            ? 'border-plum bg-butter text-plum font-semibold'
                            : 'border-border bg-ivory text-plum-soft hover:text-plum',
                        )}
                      >
                        <Eye className="size-3.5" aria-hidden="true" />
                        {previewing ? 'Previewing' : 'Preview on Moki'}
                      </button>

                      {item.owned ? (
                        <button
                          type="button"
                          disabled={busyId === item.id}
                          onClick={() => void handleEquipOrToggle(item.id, item.kind)}
                          className={cn(
                            'inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-semibold transition-colors',
                            equipped
                              ? 'bg-mint text-plum'
                              : 'bg-plum text-ivory hover:opacity-90',
                          )}
                        >
                          {equipped && <Check className="size-3.5" aria-hidden="true" />}
                          {equipped ? 'Equipped (Unequip)' : 'Wear'}
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={!canAfford || busyId === item.id}
                          onClick={() => void handleBuy(item.id, item.kind)}
                          className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-1.5 text-xs font-semibold text-ivory transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          <Coins className="size-3.5" aria-hidden="true" />
                          Unlock · {item.price}
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          {tab === 'themes' && (
            <div className="grid gap-3 sm:grid-cols-2">
              {themeItems.map((item) => {
                const themeSlug = item.id.replace('theme:', '')
                const equipped = isEquipped(item.id, item.kind)
                const previewing = isPreviewed(item.id, item.kind)
                const canAfford = (prog?.moki_coins ?? 0) >= item.price

                return (
                  <div
                    key={item.id}
                    className={cn(
                      'flex flex-col justify-between rounded-3xl border bg-white p-4 shadow-soft transition-all',
                      previewing
                        ? 'border-plum ring-2 ring-butter'
                        : equipped
                          ? 'border-plum ring-2 ring-lavender'
                          : 'border-border',
                    )}
                  >
                    <div>
                      {/* Miniature Live Theme UI Mockup */}
                      <div
                        data-moki-theme={themeSlug}
                        className="mb-3 overflow-hidden rounded-2xl border border-border bg-ivory p-2.5 text-plum"
                      >
                        <div className="flex items-center gap-2">
                          <div className="flex w-12 shrink-0 flex-col gap-1 rounded-xl border border-border bg-(--sidebar) p-1.5">
                            <span className="h-1.5 w-7 rounded-full bg-plum/80" />
                            <span className="h-1.5 w-8 rounded-full bg-lavender" />
                            <span className="h-1.5 w-6 rounded-full bg-mint" />
                          </div>
                          <div className="flex flex-1 items-center justify-between rounded-xl border border-border bg-white/90 px-2.5 py-2">
                            <div className="space-y-1">
                              <span className="block h-1.5 w-16 rounded-full bg-plum/80" />
                              <span className="block h-1.5 w-10 rounded-full bg-plum-soft/40" />
                            </div>
                            <span className="rounded-full bg-butter px-2 py-0.5 font-rounded text-[10px] font-semibold text-plum">
                              Theme
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <h3 className="font-serif text-lg text-plum">{item.name}</h3>
                          <p className="mt-0.5 text-xs text-plum-soft">{item.description}</p>
                        </div>
                        {!item.owned && (
                          <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-butter/70 px-2 py-0.5 font-rounded text-[11px] font-semibold text-plum">
                            <Coins className="size-3" aria-hidden="true" />
                            {item.price}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => togglePreview(item.id, item.kind)}
                        className={cn(
                          'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors',
                          previewing
                            ? 'border-plum bg-butter text-plum font-semibold'
                            : 'border-border bg-ivory text-plum-soft hover:text-plum',
                        )}
                      >
                        <Eye className="size-3.5" aria-hidden="true" />
                        {previewing ? 'Previewing live' : 'Preview theme'}
                      </button>

                      {item.owned ? (
                        <button
                          type="button"
                          disabled={equipped || busyId === item.id}
                          onClick={() => void handleEquipOrToggle(item.id, item.kind)}
                          className={cn(
                            'inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-semibold',
                            equipped ? 'bg-mint text-plum' : 'bg-plum text-ivory',
                          )}
                        >
                          {equipped && <Check className="size-3.5" aria-hidden="true" />}
                          {equipped ? 'Active theme' : 'Apply theme'}
                        </button>
                      ) : (
                        <button
                          type="button"
                          disabled={!canAfford || busyId === item.id}
                          onClick={() => void handleBuy(item.id, item.kind)}
                          className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-1.5 text-xs font-semibold text-ivory disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          <Coins className="size-3.5" aria-hidden="true" />
                          Unlock · {item.price}
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          {tab === 'sage' && (
            <div className="rounded-3xl border border-lavender bg-white p-6 shadow-soft">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-lavender px-3 py-1 font-rounded text-xs font-semibold text-plum">
                    {prog?.sage_unlocked ? (
                      <>
                        <Sparkles className="size-3.5" aria-hidden="true" />
                        Unlocked Capability
                      </>
                    ) : (
                      <>
                        <Lock className="size-3.5" aria-hidden="true" />
                        Hidden Study Specialist
                      </>
                    )}
                  </span>
                  <h3 className="mt-2 font-serif text-2xl text-plum">
                    {prog?.sage_unlocked ? 'Sage — Deep-Learning Mentor' : '??? — Mystery Study Agent'}
                  </h3>
                  <p className="mt-1 max-w-xl text-sm text-plum-soft">
                    {prog?.sage_unlocked
                      ? 'Sage creates Feynman explanations, active-recall quizzes, and focused study drills tailored to your profile.'
                      : 'Stay focused, hit your daily targets, and build a streak to unlock a secret study & learning specialist.'}
                  </p>
                </div>
              </div>

              {!prog?.sage_unlocked ? (
                <div className="mt-5 space-y-3 rounded-2xl bg-ivory p-4">
                  <div className="flex items-center justify-between text-xs font-medium text-plum">
                    <span>Moki Coins</span>
                    <span>
                      {prog?.moki_coins ?? 0} / {sageReq?.coins ?? 500}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-xs font-medium text-plum">
                    <span>Daily Streak</span>
                    <span>
                      {prog?.current_streak ?? 0} / {sageReq?.streak ?? 5} days
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-2 pt-2">
                    <button
                      type="button"
                      disabled={!sageReq?.eligible || busyId === 'sage'}
                      onClick={() => void handleUnlockSage()}
                      className="rounded-full bg-plum px-5 py-2 text-xs font-semibold text-ivory disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      Unlock Sage ({sageReq?.coins ?? 500} Coins)
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMokiStudioOpen(false)
                        setView('activity')
                      }}
                      className="rounded-full border border-border bg-white px-4 py-2 text-xs font-medium text-plum hover:bg-lavender/30"
                    >
                      Earn in Focus Arena
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-5">
                  <button
                    type="button"
                    onClick={() => {
                      setMokiStudioOpen(false)
                      sendMessage('/sage Teach me a tough concept with a 3-question active-recall quiz')
                      setView('chat')
                    }}
                    className="rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory"
                  >
                    Study with Sage in Ask Moki
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
