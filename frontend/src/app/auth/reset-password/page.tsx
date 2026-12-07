'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, CheckCircle2, KeyRound } from 'lucide-react'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo } from '@/components/moki-logo'
import {
  getSupabaseBrowserClient,
  initializeAuthSession,
  isSupabaseAuthConfigured,
  updateAccountPassword,
} from '@/lib/auth'

export default function ResetPasswordPage() {
  const router = useRouter()
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [checkingSession, setCheckingSession] = useState(true)
  const [hasRecoverySession, setHasRecoverySession] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  const supabaseReady = isSupabaseAuthConfigured()

  useEffect(() => {
    let active = true
    const supabase = getSupabaseBrowserClient()
    let sub: { unsubscribe: () => void } | null = null

    if (supabase) {
      const { data } = supabase.auth.onAuthStateChange((event, session) => {
        if (!active) return
        if (event === 'PASSWORD_RECOVERY' || session?.user) {
          setHasRecoverySession(true)
          setCheckingSession(false)
        }
      })
      sub = data.subscription
    }

    void initializeAuthSession()
      .then((user) => {
        if (!active) return
        if (user) setHasRecoverySession(true)
      })
      .finally(() => {
        if (active) setCheckingSession(false)
      })

    return () => {
      active = false
      sub?.unsubscribe()
    }
  }, [])

  async function handleReset(e: React.FormEvent) {
    e.preventDefault()
    if (submitting) return
    setError(null)

    if (password.length < 6) {
      setError('New password must be at least 6 characters.')
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match. Please enter the same new password twice.')
      return
    }

    setSubmitting(true)
    try {
      await updateAccountPassword(password)
      setDone(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update your password.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="relative flex min-h-dvh flex-col justify-between bg-ivory px-4 py-8 sm:px-6">
      <div className="mx-auto flex w-full max-w-5xl items-center justify-between">
        <Link href="/" aria-label="Moki home">
          <MokiLogo />
        </Link>
        <Link
          href="/login"
          className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-4 py-2 text-sm font-medium text-plum shadow-soft transition-colors hover:bg-muted"
        >
          <ArrowLeft className="size-4" aria-hidden="true" /> Sign In
        </Link>
      </div>

      <main className="mx-auto my-8 w-full max-w-md animate-pop-in">
        <div className="rounded-[2rem] border border-border bg-white p-7 shadow-lift sm:p-8">
          <div className="mb-4 flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-lavender/60 px-3 py-1 font-rounded text-xs font-medium text-plum">
              <KeyRound className="size-3.5" aria-hidden="true" />
              Password Recovery
            </span>
            <MokiCompanion
              expression={done ? 'celebrating' : error ? 'oops' : submitting ? 'thinking' : 'idle'}
              size="sm"
              className="-my-4 scale-75"
            />
          </div>

          {done ? (
            <div>
              <div className="mb-3 inline-flex size-11 items-center justify-center rounded-2xl bg-mint/70 text-[#2f7d57]">
                <CheckCircle2 className="size-6" aria-hidden="true" />
              </div>
              <h1 className="font-serif text-2xl text-plum">Password updated</h1>
              <p className="mt-2 text-sm text-plum-soft">
                Your Moki password has been changed securely. You can head straight into your workspace.
              </p>
              <button
                type="button"
                onClick={() => router.replace('/app')}
                className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-full bg-plum px-5 py-3 text-sm font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5"
              >
                Open Moki Workspace <ArrowRight className="size-4" aria-hidden="true" />
              </button>
            </div>
          ) : checkingSession ? (
            <div className="py-6 text-center">
              <h1 className="font-serif text-2xl text-plum">Verifying recovery link…</h1>
              <p className="mt-2 text-sm text-plum-soft">
                Checking your secure Supabase reset session.
              </p>
            </div>
          ) : !supabaseReady || !hasRecoverySession ? (
            <div>
              <h1 className="font-serif text-2xl text-plum">Reset link expired or missing</h1>
              <p className="mt-2 text-sm text-plum-soft">
                {!supabaseReady
                  ? 'Supabase Auth is not configured for this environment.'
                  : 'For your security, password reset links are single-use and expire quickly. Request a fresh link from Sign In.'}
              </p>
              <Link
                href="/login?mode=forgot"
                className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-full bg-plum px-5 py-3 text-sm font-semibold text-ivory shadow-soft"
              >
                Request a new reset link <ArrowRight className="size-4" aria-hidden="true" />
              </Link>
            </div>
          ) : (
            <>
              <h1 className="font-serif text-2xl text-plum">Choose a new password</h1>
              <p className="mt-1.5 text-sm text-plum-soft">
                Enter your new password below. Use at least 6 characters (a longer passphrase is even better).
              </p>

              <form onSubmit={handleReset} className="mt-5 space-y-3.5">
                <div>
                  <label htmlFor="new-password" className="mb-1.5 block text-xs font-semibold text-plum">
                    New password
                  </label>
                  <input
                    id="new-password"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="At least 6 characters"
                    required
                    minLength={6}
                    autoComplete="new-password"
                    className="w-full rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
                  />
                </div>

                <div>
                  <label htmlFor="confirm-password" className="mb-1.5 block text-xs font-semibold text-plum">
                    Confirm new password
                  </label>
                  <input
                    id="confirm-password"
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Repeat your new password"
                    required
                    minLength={6}
                    autoComplete="new-password"
                    className="w-full rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full rounded-full bg-plum py-3 text-sm font-semibold text-ivory shadow-soft transition-all hover:-translate-y-0.5 disabled:opacity-50"
                >
                  {submitting ? 'Updating password…' : 'Update password'}
                </button>
              </form>

              {error && (
                <div
                  role="alert"
                  className="mt-4 rounded-2xl border border-destructive/30 bg-peach/40 px-3.5 py-2.5 text-xs text-plum"
                >
                  {error}
                </div>
              )}
            </>
          )}
        </div>
      </main>

      <p className="text-center font-rounded text-xs text-plum-soft">
        Protected by Supabase Auth password recovery verification.
      </p>
    </div>
  )
}
