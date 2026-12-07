'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo } from '@/components/moki-logo'
import { getSupabaseBrowserClient, initializeAuthSession } from '@/lib/auth'
import { warmUpBackend } from '@/workflow/client'

// Single-flight cache prevents StrictMode double-mounts or auto-detection from
// exchanging the same PKCE code twice (which otherwise deletes code_verifier).
const pendingCodeExchanges = new Map<string, Promise<string | null>>()

async function ensurePkceSession(code: string): Promise<string | null> {
  const existing = pendingCodeExchanges.get(code)
  if (existing) return existing

  const run = (async () => {
    const supabase = getSupabaseBrowserClient()
    if (!supabase) return 'Supabase authentication is not configured.'

    const alreadySignedIn = await initializeAuthSession()
    if (alreadySignedIn) return null

    const { error } = await supabase.auth.exchangeCodeForSession(code)
    if (!error) return null

    // Wait briefly in case createBrowserClient's detectSessionInUrl finished concurrently.
    await new Promise((resolve) => window.setTimeout(resolve, 250))
    const recovered = await initializeAuthSession()
    if (recovered) return null

    return error.message
  })()

  pendingCodeExchanges.set(code, run)
  try {
    return await run
  } finally {
    window.setTimeout(() => pendingCodeExchanges.delete(code), 5000)
  }
}

function sanitizeSafeNextPath(rawNext: string | null, isRecovery: boolean): string {
  if (isRecovery) return '/auth/reset-password'
  if (rawNext && rawNext.startsWith('/') && !rawNext.startsWith('//')) {
    return rawNext
  }
  return '/app'
}

export default function AuthCallbackPage() {
  const router = useRouter()
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    void warmUpBackend()

    async function completeAuth() {
      if (typeof window === 'undefined') return
      const url = new URL(window.location.href)
      const hashParams = new URLSearchParams(url.hash.replace(/^#/, ''))
      const oauthError =
        url.searchParams.get('error_description') ||
        url.searchParams.get('error') ||
        hashParams.get('error_description') ||
        hashParams.get('error')
      if (oauthError) {
        if (!active) return
        setErrorMessage(oauthError)
        return
      }

      const isRecovery =
        url.searchParams.get('type') === 'recovery' ||
        hashParams.get('type') === 'recovery' ||
        url.searchParams.get('next') === '/auth/reset-password'
      const destination = sanitizeSafeNextPath(url.searchParams.get('next'), isRecovery)

      // Handle hash-based Supabase recovery or implicit tokens if provided
      const hashAccessToken = hashParams.get('access_token')
      const hashRefreshToken = hashParams.get('refresh_token')
      if (hashAccessToken && hashRefreshToken) {
        const supabase = getSupabaseBrowserClient()
        if (supabase) {
          const { error: setSessionErr } = await supabase.auth.setSession({
            access_token: hashAccessToken,
            refresh_token: hashRefreshToken,
          })
          if (setSessionErr && active) {
            setErrorMessage(setSessionErr.message)
            return
          }
        }
      }

      const existingSession = await initializeAuthSession()
      if (!active) return
      if (existingSession) {
        router.replace(destination)
        return
      }

      const code = url.searchParams.get('code')
      if (code) {
        const exchangeErr = await ensurePkceSession(code)
        if (!active) return
        if (exchangeErr) {
          setErrorMessage(exchangeErr)
          return
        }
      }

      const sessionUser = await initializeAuthSession()
      if (!active) return
      if (sessionUser) {
        router.replace(destination)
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
            <div className="mt-5 flex flex-wrap justify-center gap-2.5">
              <Link
                href="/login"
                className="inline-flex items-center justify-center rounded-full bg-plum px-6 py-2.5 text-sm font-semibold text-ivory shadow-soft"
              >
                Back to Sign In
              </Link>
              <Link
                href="/status"
                className="inline-flex items-center justify-center rounded-full border border-border bg-ivory px-5 py-2.5 text-sm font-medium text-plum hover:bg-muted"
              >
                Troubleshoot
              </Link>
            </div>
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
