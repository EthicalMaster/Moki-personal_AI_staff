const URL_REGEX = /https?:\/\/[^\s'"]+/gi

export function toFriendlyErrorMessage(
  raw?: string | null,
  fallback = 'Something didn’t go as planned. Please try again in a moment.',
): string {
  if (!raw || typeof raw !== 'string') return fallback
  const trimmed = raw.trim()
  if (!trimmed) return fallback
  const lower = trimmed.toLowerCase()

  if (lower.includes('error sending recovery email')) {
    return 'Password reset emails are temporarily unavailable from our mail provider. If you normally use Google, choose "Continue with Google" below — otherwise please try again in a few minutes.'
  }

  if (lower.includes('error sending confirmation email') || lower.includes('sending confirmation')) {
    return 'We couldn’t send the verification email right now. Try "Continue with Google" for instant sign-in, or try creating your account again in a few minutes.'
  }

  if (lower.includes('email rate limit') || lower.includes('over_email_send_rate_limit')) {
    return 'Too many emails were requested in a short time. Please wait a few minutes before requesting another link, or sign in with Google.'
  }

  if (lower.includes('invalid login credentials')) {
    return 'That email or password didn’t match. Double-check your details, try "Forgot password?", or use "Continue with Google".'
  }

  if (lower.includes('email not confirmed')) {
    return 'Your email isn’t verified yet. Check your inbox for the confirmation link, or sign in with Google.'
  }

  if (lower.includes('user already registered') || lower.includes('already been registered')) {
    return 'An account with this email already exists — try switching to Sign In instead.'
  }

  if (lower.includes('task type must be fixed or flexible')) {
    return 'Could you clarify when this should happen — a specific date and time, or a duration and deadline?'
  }

  if (
    lower.includes('409 conflict') ||
    lower.includes('workspace_tasks') ||
    lower.includes('pgrst') ||
    lower.includes('supabase.co')
  ) {
    return 'A scheduling conflict or save hiccup prevented that update from finishing. Please try your request again.'
  }

  if (lower.includes('failed to fetch') || lower.includes('networkerror') || lower.includes('load failed')) {
    return 'Still connecting to the Moki server — it may be waking up. Give it a few seconds and try again.'
  }

  if (lower.includes('rate limit') || lower.includes('too many requests') || lower.includes('429')) {
    return 'Moki is handling a lot of requests right now. Wait a few seconds and try again.'
  }

  if (lower.includes('502') || lower.includes('503') || lower.includes('504') || lower.includes('internal server error')) {
    return 'Our workspace service is briefly catching up. Please try again in a moment.'
  }

  const withoutUrls = trimmed
    .replace(/For more information check:\s*https?:\/\/\S+/gi, '')
    .replace(URL_REGEX, '')
    .replace(/Client error '\d+ [^']*' for url\s*'?/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim()

  if (!withoutUrls || withoutUrls.length < 4) {
    return fallback
  }
  return withoutUrls
}
