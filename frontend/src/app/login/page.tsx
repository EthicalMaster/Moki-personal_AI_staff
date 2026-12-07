'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useRef, useState } from 'react'
import { ArrowRight, CheckCircle2, Info, LogOut, ShieldCheck, Sparkles } from 'lucide-react'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo } from '@/components/moki-logo'
import { toFriendlyErrorMessage } from '@/lib/friendly-errors'
import {
  getGoogleClientId,
  initializeAuthSession,
  isLocalDevAuthEnabled,
  isSupabaseAuthConfigured,
  requestPasswordReset,
  signInLocalDevWorkspace,
  signInWithEmail,
  signInWithGoogle,
  signInWithGoogleCredential,
  signOutAuth,
  signUpWithEmail,
  subscribeAuth,
  type AuthUser,
} from '@/lib/auth'
import { cn } from '@/lib/utils'
import { warmUpBackend } from '@/workflow/client'

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (config: {
            client_id: string
            callback: (response: { credential: string }) => void
            error_callback?: (error: { type?: string; message?: string }) => void
          }) => void
          renderButton: (
            el: HTMLElement,
            options: Record<string, string | number>,
          ) => void
        }
      }
    }
  }
}

export default function LoginPage() {
  const router = useRouter()
  const [mode, setMode] = useState<'login' | 'signup' | 'forgot'>('login')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<string | null>(null)
  const [user, setUser] = useState<AuthUser | null>(null)
  const [referralBanner, setReferralBanner] = useState<string | null>(null)
  const [resetCooldown, setResetCooldown] = useState(0)

  const googleBtnRef = useRef<HTMLDivElement>(null)
  const supabaseReady = isSupabaseAuthConfigured()
  const localDevReady = isLocalDevAuthEnabled()
  const googleClientId = getGoogleClientId()

  useEffect(() => {
    void warmUpBackend()
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search)
      const callbackError = params.get('error')
      if (callbackError) setError(callbackError)
      if (params.get('mode') === 'forgot') setMode('forgot')
      const refCode = params.get('ref')?.trim().toUpperCase()
      if (refCode) {
        window.localStorage.setItem('moki_pending_referral_code', refCode)
        setReferralBanner(refCode)
      }
    }
    const unsub = subscribeAuth(setUser)
    void initializeAuthSession().then(setUser)
    return unsub
  }, [])

  useEffect(() => {
    if (resetCooldown <= 0) return
    const timer = window.setInterval(() => {
      setResetCooldown((sec) => (sec > 1 ? sec - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [resetCooldown])

  useEffect(() => {
    if (user || !googleClientId || !googleBtnRef.current) return
    let cancelled = false

    const loadAndRender = () => {
      if (cancelled || !googleBtnRef.current) return false
      if (!window.google?.accounts?.id) return false
      window.google.accounts.id.initialize({
        client_id: googleClientId,
        callback: (response) => {
          setError(null)
          setSubmitting(true)
          void signInWithGoogleCredential(response.credential)
            .then(() => router.push('/app'))
            .catch((err: unknown) => {
              setError(err instanceof Error ? err.message : 'Google sign-in failed.')
            })
            .finally(() => setSubmitting(false))
        },
        error_callback: (err) => {
          const reason = err?.type || err?.message || 'popup_closed_or_blocked'
          setError(
            `Google popup could not open (${reason}). Check Google Cloud Authorized JavaScript origins for this domain or use "Continue with Google (Supabase OAuth)" above.`,
          )
        },
      })
      googleBtnRef.current.innerHTML = ''
      window.google.accounts.id.renderButton(googleBtnRef.current, {
        theme: 'outline',
        size: 'large',
        text: 'continue_with',
        shape: 'pill',
        width: 320,
      })
      return true
    }

    if (!document.getElementById('google-gsi-script')) {
      const script = document.createElement('script')
      script.id = 'google-gsi-script'
      script.src = 'https://accounts.google.com/gsi/client'
      script.async = true
      script.defer = true
      document.head.appendChild(script)
    }

    if (!loadAndRender()) {
      const interval = window.setInterval(() => {
        if (loadAndRender()) window.clearInterval(interval)
      }, 250)
      const timeout = window.setTimeout(() => window.clearInterval(interval), 8000)
      return () => {
        cancelled = true
        window.clearInterval(interval)
        window.clearTimeout(timeout)
      }
    }
    return () => {
      cancelled = true
    }
  }, [user, googleClientId, router])

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (submitting) return
    setError(null)
    setInfo(null)
    setSubmitting(true)

    try {
      if (mode === 'forgot') {
        if (resetCooldown > 0) return
        await requestPasswordReset(email)
        setResetCooldown(60)
        setInfo(
          `If an account exists for ${email.trim().toLowerCase()}, a password reset link has been sent. Open it to set a new password.`,
        )
      } else if (mode === 'signup') {
        const res = await signUpWithEmail(name, email, password)
        if (res.needsEmailConfirmation) {
          setInfo('Account created! Check your email inbox to confirm your address before signing in.')
        } else {
          router.push('/app')
        }
      } else {
        await signInWithEmail(email, password)
        router.push('/app')
      }
    } catch (err) {
      const raw = err instanceof Error ? err.message : 'Authentication failed.'
      setError(toFriendlyErrorMessage(raw))
    } finally {
      setSubmitting(false)
    }
  }

  async function handleSupabaseGoogle() {
    setError(null)
    setSubmitting(true)
    try {
      await signInWithGoogle()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Google sign-in could not start.')
      setSubmitting(false)
    }
  }

  function handleLocalDevContinue() {
    setError(null)
    try {
      signInLocalDevWorkspace()
      router.push('/app')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Local workspace sign-in unavailable.')
    }
  }

  return (
    <div className="relative flex min-h-dvh flex-col justify-between bg-ivory px-4 py-8 sm:px-6">
      <div className="mx-auto flex w-full max-w-5xl items-center justify-between">
        <Link href="/" aria-label="Moki home">
          <MokiLogo />
        </Link>
        <Link
          href="/app"
          className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-4 py-2 text-sm font-medium text-plum shadow-soft transition-colors hover:bg-muted"
        >
          Workspace <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
      </div>

      <main className="mx-auto my-8 w-full max-w-md animate-pop-in">
        <div className="rounded-[2rem] border border-border bg-white p-7 shadow-lift sm:p-8">
          {user ? (
            <div className="text-center">
              {user.avatar ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={user.avatar}
                  alt={user.name}
                  className="mx-auto size-16 rounded-full object-cover ring-4 ring-lavender/60"
                />
              ) : (
                <span className="mx-auto flex size-16 items-center justify-center rounded-full bg-lavender font-serif text-2xl text-plum">
                  {(user.name[0] || 'M').toUpperCase()}
                </span>
              )}
              <h1 className="mt-4 font-serif text-2xl text-plum">{user.name}</h1>
              <p className="mt-1 text-sm text-plum-soft">{user.email}</p>
              <span className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-mint/70 px-3 py-1 font-rounded text-xs font-medium text-plum">
                <CheckCircle2 className="size-3.5 text-[#2f7d57]" aria-hidden="true" />
                {user.provider === 'google'
                  ? 'Signed in with Google'
                  : user.provider === 'supabase'
                    ? 'Signed in with Supabase'
                    : user.isLocalDev
                      ? 'Local development session'
                      : 'Signed in with Email'}
              </span>

              <div className="mt-6 flex flex-col gap-2.5">
                <Link
                  href="/app"
                  className="inline-flex items-center justify-center gap-2 rounded-full bg-plum px-5 py-3 text-sm font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5"
                >
                  Open Moki Workspace <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
                <button
                  type="button"
                  onClick={() => void signOutAuth()}
                  className="inline-flex items-center justify-center gap-2 rounded-full border border-border bg-ivory px-5 py-2.5 text-sm font-medium text-plum hover:bg-muted"
                >
                  <LogOut className="size-4" aria-hidden="true" /> Sign out
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="mb-6">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-lavender/60 px-3 py-1 font-rounded text-xs font-medium text-plum">
                    <Sparkles className="size-3.5" aria-hidden="true" />
                    {supabaseReady
                      ? 'Supabase Auth Connected'
                      : localDevReady
                        ? 'Local Dev Auth Mode'
                        : 'Authentication Setup Needed'}
                  </span>
                  <MokiCompanion
                    expression={submitting ? 'thinking' : error ? 'oops' : 'idle'}
                    size="sm"
                    className="-my-4 scale-75"
                  />
                </div>
                <h1 className="font-serif text-3xl font-medium tracking-tight text-plum">
                  Welcome back to Moki
                </h1>
                <p className="mt-1.5 text-sm text-plum-soft">
                  Sign in to access your AI crew, tasks, schedule, and notifications.
                </p>
                {referralBanner && (
                  <p className="mt-3 rounded-2xl border border-mint bg-mint/45 px-3 py-2 font-rounded text-xs font-medium text-plum">
                    Friend invite ({referralBanner}) ready — sign in &amp; complete setup to claim +50 Moki Coins!
                  </p>
                )}
              </div>

              <div
                role="tablist"
                aria-label="Authentication mode"
                className="mb-5 grid grid-cols-2 gap-1.5 rounded-2xl bg-muted p-1"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'login'}
                  onClick={() => {
                    setMode('login')
                    setError(null)
                    setInfo(null)
                  }}
                  className={cn(
                    'rounded-xl py-2 text-sm font-semibold transition-all',
                    mode === 'login' ? 'bg-white text-plum shadow-soft' : 'text-plum-soft hover:text-plum',
                  )}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'signup'}
                  onClick={() => {
                    setMode('signup')
                    setError(null)
                    setInfo(null)
                  }}
                  className={cn(
                    'rounded-xl py-2 text-sm font-semibold transition-all',
                    mode === 'signup' ? 'bg-white text-plum shadow-soft' : 'text-plum-soft hover:text-plum',
                  )}
                >
                  Create Account
                </button>
              </div>

              <form onSubmit={handleSubmit} className="space-y-3.5">
                {mode === 'signup' && (
                  <div>
                    <label htmlFor="login-name" className="mb-1.5 block text-xs font-semibold text-plum">
                      Full name
                    </label>
                    <input
                      id="login-name"
                      type="text"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="Your name"
                      required
                      className="w-full rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
                    />
                  </div>
                )}

                <div>
                  <label htmlFor="login-email" className="mb-1.5 block text-xs font-semibold text-plum">
                    Email
                  </label>
                  <input
                    id="login-email"
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    required
                    className="w-full rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
                  />
                </div>

                {mode !== 'forgot' && (
                  <div>
                    <div className="mb-1.5 flex items-center justify-between gap-2">
                      <label htmlFor="login-password" className="block text-xs font-semibold text-plum">
                        Password
                      </label>
                      {mode === 'login' && (
                        <button
                          type="button"
                          onClick={() => {
                            setMode('forgot')
                            setError(null)
                            setInfo(null)
                          }}
                          className="text-xs font-medium text-plum-soft underline-offset-2 hover:text-plum hover:underline"
                        >
                          Forgot password?
                        </button>
                      )}
                    </div>
                    <input
                      id="login-password"
                      type="password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="At least 6 characters"
                      required
                      minLength={6}
                      className="w-full rounded-2xl border border-input bg-ivory px-4 py-2.5 text-sm text-plum focus:outline-none focus:ring-4 focus:ring-lavender/50"
                    />
                  </div>
                )}

                <button
                  type="submit"
                  disabled={submitting || (mode === 'forgot' && resetCooldown > 0)}
                  className="w-full rounded-full bg-plum py-3 text-sm font-semibold text-ivory shadow-soft transition-all hover:-translate-y-0.5 disabled:opacity-50"
                >
                  {submitting
                    ? 'Please wait…'
                    : mode === 'forgot'
                      ? resetCooldown > 0
                        ? `Wait ${resetCooldown}s before resending`
                        : 'Send Password Reset Email'
                      : mode === 'signup'
                        ? 'Create Account'
                        : 'Sign In'}
                </button>

                {mode === 'forgot' && (
                  <button
                    type="button"
                    onClick={() => {
                      setMode('login')
                      setError(null)
                      setInfo(null)
                    }}
                    className="w-full rounded-full border border-border bg-ivory py-2 text-xs font-semibold text-plum hover:bg-muted"
                  >
                    Back to Sign In
                  </button>
                )}
              </form>

              {(supabaseReady || googleClientId || localDevReady) && mode !== 'forgot' && (
                <div className="my-5 flex items-center gap-3 text-xs text-plum-soft">
                  <span className="h-px flex-1 bg-border" />
                  <span>OR</span>
                  <span className="h-px flex-1 bg-border" />
                </div>
              )}

              {mode !== 'forgot' && (
                <div className="space-y-2.5">
                  {supabaseReady && (
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleSupabaseGoogle()}
                      className="flex w-full items-center justify-center gap-2 rounded-full border border-border bg-white px-4 py-2.5 text-sm font-semibold text-plum shadow-soft transition-colors hover:bg-muted disabled:opacity-50"
                    >
                      <ShieldCheck className="size-4 text-[#5e44c7]" aria-hidden="true" />
                      Continue with Google (Supabase OAuth)
                    </button>
                  )}

                  {googleClientId && (
                    <div ref={googleBtnRef} className="flex min-h-11 justify-center" />
                  )}

                  {supabaseReady && (
                    <p className="px-2 text-center font-rounded text-[11px] text-plum-soft">
                      Google Sign-In verifies identity only — Gmail and Calendar access require separate explicit consent inside Moki.
                    </p>
                  )}

                  {localDevReady && (
                    <button
                      type="button"
                      onClick={handleLocalDevContinue}
                      className="w-full rounded-full bg-butter/80 px-4 py-2.5 text-sm font-semibold text-plum transition-colors hover:bg-butter"
                    >
                      Continue with Local Dev Workspace
                    </button>
                  )}
                </div>
              )}

              {error && (
                <div
                  role="status"
                  className="mt-4 rounded-2xl border border-[#e7d4a8] bg-butter/40 px-4 py-3 text-xs text-plum"
                >
                  <div className="flex items-start gap-2.5">
                    <Info className="mt-0.5 size-4 shrink-0 text-[#8a6318]" aria-hidden="true" />
                    <div className="min-w-0 flex-1 space-y-2">
                      <p className="leading-relaxed">{error}</p>
                      {mode === 'forgot' && supabaseReady && (
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => void handleSupabaseGoogle()}
                          className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-3 py-1.5 text-[11px] font-semibold text-plum shadow-soft transition-colors hover:bg-muted disabled:opacity-50"
                        >
                          <ShieldCheck className="size-3.5 text-[#5e44c7]" aria-hidden="true" />
                          Continue with Google instead
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {info && (
                <div
                  role="status"
                  className="mt-4 rounded-2xl border border-[#93d1b0] bg-mint/50 px-3.5 py-2.5 text-xs text-plum"
                >
                  {info}
                </div>
              )}
            </>
          )}
        </div>
      </main>

      <p className="text-center font-rounded text-xs text-plum-soft">
        Protected by Supabase Auth &amp; backend principal verification.
      </p>
    </div>
  )
}
