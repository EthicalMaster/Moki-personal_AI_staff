'use client'

import Link from 'next/link'
import { useEffect } from 'react'
import { RotateCcw, Wrench } from 'lucide-react'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo } from '@/components/moki-logo'

export default function RouteError({
  error,
  reset,
}: {
  error: Error & { digest?: string }
  reset: () => void
}) {
  useEffect(() => {
    console.error('Moki UI route error:', error)
  }, [error])

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-ivory px-4 py-12 text-plum">
      <div className="w-full max-w-lg rounded-[2rem] border border-border bg-white p-8 text-center shadow-lift">
        <div className="flex justify-center">
          <MokiLogo />
        </div>

        <div className="mt-6 flex justify-center">
          <MokiCompanion expression="oops" size="md" label="Moki encountered an unexpected view error" />
        </div>

        <h1 className="mt-4 font-serif text-3xl text-plum">Something tripped up Moki</h1>
        <p className="mt-2 text-sm text-plum-soft">
          A temporary rendering or network hiccup interrupted this screen. Your saved workspace data is safe.
        </p>

        {error?.digest && (
          <p className="mt-3 rounded-xl bg-ivory px-3 py-1.5 font-mono text-xs text-plum-soft">
            Reference ID: {error.digest}
          </p>
        )}

        <div className="mt-6 flex flex-wrap items-center justify-center gap-2.5">
          <button
            type="button"
            onClick={() => reset()}
            className="inline-flex items-center gap-1.5 rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5"
          >
            <RotateCcw className="size-4" aria-hidden="true" /> Try again
          </button>
          <Link
            href="/status"
            className="inline-flex items-center gap-1.5 rounded-full border border-border bg-ivory px-5 py-2.5 text-sm font-medium text-plum hover:bg-muted"
          >
            <Wrench className="size-4" aria-hidden="true" /> Troubleshoot
          </Link>
          <Link
            href="/"
            className="rounded-full border border-border bg-white px-4 py-2.5 text-sm font-medium text-plum-soft hover:text-plum"
          >
            Home
          </Link>
        </div>
      </div>
    </div>
  )
}
