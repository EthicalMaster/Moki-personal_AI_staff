'use client'

import Link from 'next/link'
import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  ArrowLeft,
  CheckCircle2,
  Clock,
  RefreshCw,
  ShieldCheck,
  TriangleAlert,
} from 'lucide-react'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo } from '@/components/moki-logo'
import {
  initializeAuthSession,
  isLocalDevAuthEnabled,
  isSupabaseAuthConfigured,
  type AuthUser,
} from '@/lib/auth'
import { cn } from '@/lib/utils'
import {
  checkBackendHealth,
  fetchAuthMe,
  type BackendHealthResult,
} from '@/workflow/client'

type AuthVerifyState = {
  checked: boolean
  ok: boolean
  detail: string
}

export default function StatusPage() {
  const [running, setRunning] = useState(true)
  const [health, setHealth] = useState<BackendHealthResult | null>(null)
  const [authUser, setAuthUser] = useState<AuthUser | null>(null)
  const [authVerify, setAuthVerify] = useState<AuthVerifyState>({
    checked: false,
    ok: false,
    detail: 'Checking…',
  })

  const supabaseReady = isSupabaseAuthConfigured()
  const localDevReady = isLocalDevAuthEnabled()

  const runDiagnostics = useCallback(async () => {
    setRunning(true)
    const [healthRes, sessionUser] = await Promise.all([
      checkBackendHealth(),
      initializeAuthSession(),
    ])
    setHealth(healthRes)
    setAuthUser(sessionUser)

    if (!healthRes.ok) {
      setAuthVerify({
        checked: true,
        ok: false,
        detail: 'Skipped because backend /health is not reachable yet (Render may still be waking up).',
      })
      setRunning(false)
      return
    }

    if (!sessionUser && !localDevReady) {
      setAuthVerify({
        checked: true,
        ok: true,
        detail: 'No active login session yet — sign in on /login to verify /auth/me end-to-end.',
      })
      setRunning(false)
      return
    }

    try {
      const me = await fetchAuthMe()
      setAuthVerify({
        checked: true,
        ok: true,
        detail: `Verified principal '${me.user_id}' (${me.app_env} / ${me.storage_backend}).`,
      })
    } catch (err) {
      setAuthVerify({
        checked: true,
        ok: false,
        detail: err instanceof Error ? err.message : 'Backend rejected token verification.',
      })
    } finally {
      setRunning(false)
    }
  }, [localDevReady])

  useEffect(() => {
    void runDiagnostics()
  }, [runDiagnostics])

  return (
    <div className="min-h-dvh bg-ivory px-4 py-8 text-plum sm:px-6">
      <div className="mx-auto max-w-4xl">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <Link href="/" aria-label="Back to Moki home">
            <MokiLogo />
          </Link>
          <div className="flex items-center gap-2">
            <Link
              href="/app"
              className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-4 py-2 text-sm font-medium text-plum shadow-xs hover:bg-muted"
            >
              <ArrowLeft className="size-4" aria-hidden="true" />
              Workspace
            </Link>
            <button
              type="button"
              disabled={running}
              onClick={() => void runDiagnostics()}
              className="inline-flex items-center gap-1.5 rounded-full bg-plum px-4 py-2 text-sm font-semibold text-ivory shadow-soft hover:opacity-90 disabled:opacity-50"
            >
              <RefreshCw className={cn('size-4', running && 'animate-spin')} aria-hidden="true" />
              {running ? 'Checking…' : 'Wake & Retest'}
            </button>
          </div>
        </div>

        <div className="mt-8 rounded-[2rem] border border-border bg-white p-6 shadow-lift sm:p-8">
          <div className="flex flex-wrap items-center gap-5">
            <MokiCompanion
              expression={running ? 'thinking' : health?.ok ? 'applied' : 'oops'}
              size="sm"
              label="Moki diagnostics companion"
            />
            <div>
              <p className="font-rounded text-xs uppercase tracking-widest text-plum-soft">
                System Diagnostics &amp; Troubleshoot
              </p>
              <h1 className="mt-1 font-serif text-3xl text-plum">Live Service Check</h1>
              <p className="mt-1 text-sm text-plum-soft">
                Verify Render backend reachability, Supabase Auth configuration, and caller token verification.
              </p>
            </div>
          </div>

          <div className="mt-6 grid gap-4 sm:grid-cols-3">
            {/* 1. Render Backend /health */}
            <div className="rounded-3xl border border-border bg-ivory p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-rounded text-xs font-semibold text-plum">
                  <Activity className="size-4" aria-hidden="true" />
                  Backend API
                </span>
                {health?.ok ? (
                  <CheckCircle2 className="size-4 text-[#2f7d57]" aria-hidden="true" />
                ) : (
                  <TriangleAlert className="size-4 text-amber-600" aria-hidden="true" />
                )}
              </div>
              <p className="mt-2 font-serif text-lg text-plum">
                {running ? 'Pinging…' : health?.ok ? 'Online' : 'Waking / Offline'}
              </p>
              <p className="mt-1 text-xs text-plum-soft">
                {health?.ok
                  ? `${health.env} · ${health.storage} (${health.latencyMs} ms)`
                  : health?.error || 'Could not reach /health endpoint.'}
              </p>
            </div>

            {/* 2. Frontend Supabase Auth */}
            <div className="rounded-3xl border border-border bg-ivory p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-rounded text-xs font-semibold text-plum">
                  <ShieldCheck className="size-4" aria-hidden="true" />
                  Auth Client
                </span>
                {supabaseReady || localDevReady ? (
                  <CheckCircle2 className="size-4 text-[#2f7d57]" aria-hidden="true" />
                ) : (
                  <TriangleAlert className="size-4 text-amber-600" aria-hidden="true" />
                )}
              </div>
              <p className="mt-2 font-serif text-lg text-plum">
                {authUser ? 'Signed in' : supabaseReady ? 'Supabase Ready' : 'Not Configured'}
              </p>
              <p className="mt-1 text-xs text-plum-soft">
                {authUser
                  ? `${authUser.email} (${authUser.provider})`
                  : supabaseReady
                    ? 'Ready for Google OAuth or Email login.'
                    : 'Set NEXT_PUBLIC_SUPABASE_URL & KEY.'}
              </p>
            </div>

            {/* 3. End-to-End Token Check */}
            <div className="rounded-3xl border border-border bg-ivory p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-rounded text-xs font-semibold text-plum">
                  <Clock className="size-4" aria-hidden="true" />
                  Backend Auth Sync
                </span>
                {authVerify.ok ? (
                  <CheckCircle2 className="size-4 text-[#2f7d57]" aria-hidden="true" />
                ) : (
                  <TriangleAlert className="size-4 text-amber-600" aria-hidden="true" />
                )}
              </div>
              <p className="mt-2 font-serif text-lg text-plum">
                {!authVerify.checked ? 'Checking…' : authVerify.ok ? 'Healthy' : 'Attention'}
              </p>
              <p className="mt-1 text-xs text-plum-soft">{authVerify.detail}</p>
            </div>
          </div>

          {/* Actionable Troubleshoot Guide */}
          <div className="mt-8 space-y-3 rounded-3xl border border-lavender bg-lavender/20 p-5">
            <h2 className="font-serif text-xl text-plum">Quick Troubleshooting Checklist</h2>
            <ul className="list-disc space-y-2 pl-5 text-xs leading-relaxed text-plum-soft">
              <li>
                <strong className="text-plum">Render Free Tier Cold Start:</strong> After 15 minutes of inactivity, Render sleeps and takes ~30–50 seconds to wake on the first visit. Clicking <em>Wake &amp; Retest</em> above warms it immediately.
              </li>
              <li>
                <strong className="text-plum">CORS / Failed to Fetch:</strong> Confirm Render <code className="rounded bg-white px-1 py-0.5 text-plum">CORS_ORIGINS</code> is a JSON list containing your exact Vercel origin (e.g. <code className="rounded bg-white px-1 py-0.5 text-plum">[&quot;https://your-app.vercel.app&quot;]</code>), with no trailing slash.
              </li>
              <li>
                <strong className="text-plum">Google Sign-In Redirects:</strong> Add <code className="rounded bg-white px-1 py-0.5 text-plum">/auth/callback</code> under Supabase Auth → Redirect URLs, and add your Vercel domain under Google Cloud → Authorized JavaScript origins if using Google One-Tap.
              </li>
              <li>
                <strong className="text-plum">Missing Tables Error:</strong> Run SQL migrations <code className="rounded bg-white px-1 py-0.5 text-plum">0001</code> through <code className="rounded bg-white px-1 py-0.5 text-plum">0005</code> in order inside Supabase SQL Editor.
              </li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  )
}
