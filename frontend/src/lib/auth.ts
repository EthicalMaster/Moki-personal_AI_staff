'use client'

import { createBrowserClient } from '@supabase/ssr'
import type { SupabaseClient } from '@supabase/supabase-js'
import { toFriendlyErrorMessage } from '@/lib/friendly-errors'

export type AuthUser = {
  id: string
  name: string
  email: string
  avatar?: string
  provider: 'supabase' | 'google' | 'email' | 'local-dev'
  accessToken?: string
  isLocalDev: boolean
}

const LOCAL_SESSION_KEY = 'moki_auth_session_v1'
const LOCAL_USERS_KEY = 'moki_registered_users_v1'

let browserSupabase: SupabaseClient | null = null
let cachedSessionUser: AuthUser | null = null
const listeners = new Set<(user: AuthUser | null) => void>()

export function isSupabaseAuthConfigured(): boolean {
  return Boolean(
    process.env.NEXT_PUBLIC_SUPABASE_URL?.trim() &&
      process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY?.trim(),
  )
}

export function isLocalDevAuthEnabled(): boolean {
  return (
    process.env.NODE_ENV === 'development' &&
    process.env.NEXT_PUBLIC_ENABLE_LOCAL_DEV_AUTH === 'true'
  )
}

export function getGoogleClientId(): string {
  return process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID?.trim() ?? ''
}

export function getSupabaseBrowserClient(): SupabaseClient | null {
  if (!isSupabaseAuthConfigured()) return null
  if (browserSupabase) return browserSupabase
  browserSupabase = createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!.trim(),
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!.trim(),
  )
  return browserSupabase
}

function notifyListeners(user: AuthUser | null) {
  cachedSessionUser = user
  for (const listener of listeners) {
    listener(user)
  }
}

function sanitizeDevUserId(raw: string): string {
  const cleaned = raw.trim().replace(/[^A-Za-z0-9._:@-]/g, '-')
  return cleaned.slice(0, 120) || 'local-dev-user'
}

function loadLocalStorageSession(): AuthUser | null {
  if (typeof window === 'undefined') return null
  try {
    const raw = window.localStorage.getItem(LOCAL_SESSION_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<AuthUser>
    if (!parsed || typeof parsed.id !== 'string' || typeof parsed.email !== 'string') {
      return null
    }
    return {
      id: parsed.id,
      name: typeof parsed.name === 'string' && parsed.name ? parsed.name : parsed.email.split('@')[0],
      email: parsed.email,
      avatar: typeof parsed.avatar === 'string' ? parsed.avatar : undefined,
      provider: parsed.provider ?? 'local-dev',
      accessToken: typeof parsed.accessToken === 'string' ? parsed.accessToken : undefined,
      isLocalDev: parsed.isLocalDev ?? true,
    }
  } catch {
    return null
  }
}

function saveLocalStorageSession(user: AuthUser | null) {
  if (typeof window === 'undefined') return
  if (user) {
    window.localStorage.setItem(LOCAL_SESSION_KEY, JSON.stringify(user))
  } else {
    window.localStorage.removeItem(LOCAL_SESSION_KEY)
  }
  notifyListeners(user)
}

export async function initializeAuthSession(): Promise<AuthUser | null> {
  const supabase = getSupabaseBrowserClient()
  if (supabase) {
    const { data } = await supabase.auth.getSession()
    const session = data.session
    if (session?.user) {
      const meta = (session.user.user_metadata ?? {}) as Record<string, unknown>
      const user: AuthUser = {
        id: session.user.id,
        name:
          (typeof meta.full_name === 'string' && meta.full_name) ||
          (typeof meta.name === 'string' && meta.name) ||
          session.user.email?.split('@')[0] ||
          'Moki User',
        email: session.user.email ?? '',
        avatar: typeof meta.avatar_url === 'string' ? meta.avatar_url : undefined,
        provider:
          session.user.app_metadata?.provider === 'google' ? 'google' : 'supabase',
        accessToken: session.access_token,
        isLocalDev: false,
      }
      notifyListeners(user)
      return user
    }
  }

  const localUser = loadLocalStorageSession()
  if (localUser) {
    notifyListeners(localUser)
    return localUser
  }

  notifyListeners(null)
  return null
}

export function subscribeAuth(listener: (user: AuthUser | null) => void): () => void {
  listeners.add(listener)
  listener(cachedSessionUser ?? loadLocalStorageSession())

  const supabase = getSupabaseBrowserClient()
  let subscription: { unsubscribe: () => void } | null = null
  if (supabase) {
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session?.user) {
        const meta = (session.user.user_metadata ?? {}) as Record<string, unknown>
        notifyListeners({
          id: session.user.id,
          name:
            (typeof meta.full_name === 'string' && meta.full_name) ||
            (typeof meta.name === 'string' && meta.name) ||
            session.user.email?.split('@')[0] ||
            'Moki User',
          email: session.user.email ?? '',
          avatar: typeof meta.avatar_url === 'string' ? meta.avatar_url : undefined,
          provider:
            session.user.app_metadata?.provider === 'google' ? 'google' : 'supabase',
          accessToken: session.access_token,
          isLocalDev: false,
        })
      } else {
        notifyListeners(loadLocalStorageSession())
      }
    })
    subscription = data.subscription
  }

  return () => {
    listeners.delete(listener)
    subscription?.unsubscribe()
  }
}

export function getActiveAuthHeaders(): Record<string, string> {
  const current = cachedSessionUser ?? loadLocalStorageSession()
  if (current?.accessToken) {
    return {
      Authorization: `Bearer ${current.accessToken}`,
    }
  }

  if (isLocalDevAuthEnabled()) {
    if (current?.id) {
      return {
        Authorization: `Bearer dev:${sanitizeDevUserId(current.id)}`,
      }
    }
    const envDevId = process.env.NEXT_PUBLIC_DEV_USER_ID?.trim() ?? ''
    if (envDevId) {
      return {
        Authorization: `Bearer dev:${sanitizeDevUserId(envDevId)}`,
      }
    }
  }

  return {}
}

function formatAuthError(
  error: { message: string; status?: number },
  fallback: string,
): string {
  const lower = (error.message || '').toLowerCase()
  if (lower.includes('rate limit') || lower.includes('too many') || error.status === 429) {
    return 'Email rate limit reached on our auth mail provider. Wait a few minutes before requesting another link, or use "Continue with Google" for instant access.'
  }
  return toFriendlyErrorMessage(error.message, fallback)
}

export async function signInWithEmail(email: string, password: string): Promise<AuthUser> {
  const cleanEmail = email.trim().toLowerCase()
  if (!cleanEmail || !password) {
    throw new Error('Email and password are required.')
  }

  const supabase = getSupabaseBrowserClient()
  if (supabase) {
    const { data, error } = await supabase.auth.signInWithPassword({
      email: cleanEmail,
      password,
    })
    if (error) throw new Error(formatAuthError(error, 'Could not sign in with that email and password.'))
    if (!data.session?.user) throw new Error('Sign in succeeded without an active session.')
    const meta = (data.session.user.user_metadata ?? {}) as Record<string, unknown>
    const user: AuthUser = {
      id: data.session.user.id,
      name:
        (typeof meta.full_name === 'string' && meta.full_name) ||
        cleanEmail.split('@')[0],
      email: data.session.user.email ?? cleanEmail,
      avatar: typeof meta.avatar_url === 'string' ? meta.avatar_url : undefined,
      provider: 'supabase',
      accessToken: data.session.access_token,
      isLocalDev: false,
    }
    notifyListeners(user)
    return user
  }

  if (!isLocalDevAuthEnabled()) {
    throw new Error(
      'Supabase Auth is not configured. Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY.',
    )
  }

  const usersRaw = typeof window !== 'undefined' ? window.localStorage.getItem(LOCAL_USERS_KEY) : null
  const users = usersRaw ? (JSON.parse(usersRaw) as Array<Record<string, string>>) : []
  const matched = users.find((u) => u.email === cleanEmail && u.password === password)
  if (!matched) {
    throw new Error('Invalid email or password for local dev account.')
  }
  const user: AuthUser = {
    id: sanitizeDevUserId(matched.id || cleanEmail),
    name: matched.name || cleanEmail.split('@')[0],
    email: cleanEmail,
    provider: 'email',
    isLocalDev: true,
  }
  saveLocalStorageSession(user)
  return user
}

export async function signUpWithEmail(
  name: string,
  email: string,
  password: string,
): Promise<{ user: AuthUser | null; needsEmailConfirmation: boolean }> {
  const cleanName = name.trim()
  const cleanEmail = email.trim().toLowerCase()
  if (!cleanName) throw new Error('Please enter your full name.')
  if (!cleanEmail || !cleanEmail.includes('@')) throw new Error('Please enter a valid email address.')
  if (!password || password.length < 6) throw new Error('Password must be at least 6 characters.')

  const supabase = getSupabaseBrowserClient()
  if (supabase) {
    const emailRedirectTo =
      typeof window !== 'undefined' ? `${window.location.origin}/auth/callback` : undefined
    const { data, error } = await supabase.auth.signUp({
      email: cleanEmail,
      password,
      options: {
        data: { full_name: cleanName },
        emailRedirectTo,
      },
    })
    if (error) throw new Error(formatAuthError(error, 'Could not create your account right now.'))
    if (!data.session?.user) {
      return { user: null, needsEmailConfirmation: true }
    }
    const user: AuthUser = {
      id: data.session.user.id,
      name: cleanName,
      email: data.session.user.email ?? cleanEmail,
      provider: 'supabase',
      accessToken: data.session.access_token,
      isLocalDev: false,
    }
    notifyListeners(user)
    return { user, needsEmailConfirmation: false }
  }

  if (!isLocalDevAuthEnabled()) {
    throw new Error(
      'Supabase Auth is not configured. Set NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY.',
    )
  }

  const usersRaw = typeof window !== 'undefined' ? window.localStorage.getItem(LOCAL_USERS_KEY) : null
  const users = usersRaw ? (JSON.parse(usersRaw) as Array<Record<string, string>>) : []
  if (users.some((u) => u.email === cleanEmail)) {
    throw new Error('An account with this email already exists.')
  }
  const newId = sanitizeDevUserId(cleanEmail)
  users.push({ id: newId, name: cleanName, email: cleanEmail, password })
  window.localStorage.setItem(LOCAL_USERS_KEY, JSON.stringify(users))

  const user: AuthUser = {
    id: newId,
    name: cleanName,
    email: cleanEmail,
    provider: 'email',
    isLocalDev: true,
  }
  saveLocalStorageSession(user)
  return { user, needsEmailConfirmation: false }
}

export async function signInWithGoogle(): Promise<void> {
  const supabase = getSupabaseBrowserClient()
  if (!supabase) {
    throw new Error(
      'Google OAuth via Supabase requires NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY.',
    )
  }
  const redirectTo =
    typeof window !== 'undefined' ? `${window.location.origin}/auth/callback` : undefined
  const { data, error } = await supabase.auth.signInWithOAuth({
    provider: 'google',
    options: { redirectTo },
  })
  if (error) throw new Error(formatAuthError(error, 'Google sign-in could not start.'))
  if (data?.url && typeof window !== 'undefined') {
    window.location.assign(data.url)
  }
}

export async function signInWithGoogleCredential(credential: string): Promise<AuthUser> {
  const supabase = getSupabaseBrowserClient()
  if (supabase) {
    const { data, error } = await supabase.auth.signInWithIdToken({
      provider: 'google',
      token: credential,
    })
    if (error) throw new Error(formatAuthError(error, 'Google sign-in could not be completed.'))
    if (!data.session?.user) throw new Error('Google sign-in did not return a session.')
    const meta = (data.session.user.user_metadata ?? {}) as Record<string, unknown>
    const user: AuthUser = {
      id: data.session.user.id,
      name:
        (typeof meta.full_name === 'string' && meta.full_name) ||
        (typeof meta.name === 'string' && meta.name) ||
        data.session.user.email?.split('@')[0] ||
        'Google User',
      email: data.session.user.email ?? '',
      avatar: typeof meta.avatar_url === 'string' ? meta.avatar_url : undefined,
      provider: 'google',
      accessToken: data.session.access_token,
      isLocalDev: false,
    }
    notifyListeners(user)
    return user
  }

  if (!isLocalDevAuthEnabled()) {
    throw new Error('Supabase Auth is not configured for production Google sign-in.')
  }

  // Decode Google ID token in local dev mode so developer can test Google Sign-In UI locally.
  const base64Url = credential.split('.')[1] ?? ''
  const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/')
  const jsonPayload = decodeURIComponent(
    atob(base64)
      .split('')
      .map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
      .join(''),
  )
  const payload = JSON.parse(jsonPayload) as Record<string, string>
  if (!payload.email) throw new Error('Could not read Google account email.')

  const user: AuthUser = {
    id: sanitizeDevUserId(payload.email),
    name: payload.name || payload.email.split('@')[0],
    email: payload.email.toLowerCase(),
    avatar: payload.picture,
    provider: 'google',
    isLocalDev: true,
  }
  saveLocalStorageSession(user)
  return user
}

export function signInLocalDevWorkspace(customUserId?: string): AuthUser {
  if (!isLocalDevAuthEnabled()) {
    throw new Error('Local dev workspace sign-in is only enabled in development.')
  }
  const uid = sanitizeDevUserId(
    customUserId || process.env.NEXT_PUBLIC_DEV_USER_ID || 'local-dev-user',
  )
  const user: AuthUser = {
    id: uid,
    name: uid,
    email: `${uid}@local.moki`,
    provider: 'local-dev',
    isLocalDev: true,
  }
  saveLocalStorageSession(user)
  return user
}

export async function signOutAuth(): Promise<void> {
  const supabase = getSupabaseBrowserClient()
  if (supabase) {
    await supabase.auth.signOut()
  }
  saveLocalStorageSession(null)
}

export async function requestPasswordReset(email: string): Promise<void> {
  const cleanEmail = email.trim().toLowerCase()
  if (!cleanEmail || !cleanEmail.includes('@')) {
    throw new Error('Please enter a valid email address.')
  }

  const supabase = getSupabaseBrowserClient()
  if (!supabase) {
    throw new Error(
      'Password reset emails require Supabase Auth (NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY).',
    )
  }

  const redirectTo =
    typeof window !== 'undefined'
      ? `${window.location.origin}/auth/callback?next=/auth/reset-password&type=recovery`
      : undefined
  const { error } = await supabase.auth.resetPasswordForEmail(cleanEmail, {
    redirectTo,
  })
  if (error) {
    throw new Error(
      formatAuthError(
        error,
        'Password reset emails are temporarily unavailable. Try "Continue with Google" or try again in a few minutes.',
      ),
    )
  }
}

export async function updateAccountPassword(newPassword: string): Promise<void> {
  if (!newPassword || newPassword.length < 6) {
    throw new Error('New password must be at least 6 characters.')
  }

  const supabase = getSupabaseBrowserClient()
  if (!supabase) {
    throw new Error('Password updates require an active Supabase Auth configuration.')
  }

  const { data: sessionData } = await supabase.auth.getSession()
  if (!sessionData.session) {
    throw new Error(
      'Your password recovery session has expired or is missing. Please request a fresh reset email.',
    )
  }

  const { error } = await supabase.auth.updateUser({ password: newPassword })
  if (error) {
    throw new Error(formatAuthError(error, 'Unable to update your password right now.'))
  }
  await initializeAuthSession()
}
