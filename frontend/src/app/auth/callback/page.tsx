'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo } from '@/components/moki-logo'
import { getSupabaseBrowserClient, initializeAuthSession } from '@/lib/auth'

export default function AuthCallbackPage() {
  const router = useRouter()
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  useEffect(() => {
    let active = true

    async function completeAuth() {
      if (typeof window === 'undefined') return
      const url = new URL(window.location.href)
      const oauthError =
        url.searchParams.get('error_description') || url.searchParams.get('error')
      if (oauthError) {
        if (!active) return
        setErrorMessage(oauthError)
        return
      }

      const code = url.searchParams.get('code')
      const supabase = getSupabaseBrowserClient()
      if (code && supabase) {
        const { error } = await supabase.auth.exchangeCodeForSession(code)
        if (error) {
          if (!active) return
          setErrorMessage(error.message)
          return
        }
      }

      const sessionUser = await initializeAuthSession()
      if (!active) return
      if (sessionUser) {
        router.replace('/app')
        return
      }
      setErrorMessage('Sign-in did not establish an active session. Please try again.')
    }

    void completeAuth()
    return () => {
      active = false
    }
  }, [router])

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-ivory px-4 py-12">
      <div className="w-full max-w-md rounded-4xl border border-border bg-white p-8 text-center shadow-lift">
        <div className="flex justify-center">
          <MokiLogo />
        </div>

        <div className="mt-6 flex justify-center">
          <MokiCompanion
            expression={errorMessage ? 'oops' : 'thinking'}
            size="md"
            label={errorMessage ? 'Sign-in interrupted' : 'Completing Moki sign-in'}
          />
        </div>

        {errorMessage ? (
          <>
            <h1 className="mt-4 font-serif text-2xl text-plum">Couldn&apos;t finish sign-in</h1>
            <p className="mt-2 rounded-2xl border border-destructive/30 bg-peach/40 px-4 py-2.5 text-xs text-plum">
              {errorMessage}
            </p>
            <Link
              href="/login"
              className="mt-5 inline-flex items-center justify-center rounded-full bg-plum px-6 py-2.5 text-sm font-semibold text-ivory shadow-soft"
            >
              Back to Sign In
            </Link>
          </>
        ) : (
          <>
            <h1 className="mt-4 font-serif text-2xl text-plum">Signing you in…</h1>
            <p className="mt-1.5 text-sm text-plum-soft">
              Connecting your verified session to your Moki workspace.
            </p>
          </>
        )}
      </div>
    </div>
  )
}
