import { appLink } from '@appy/config'

/** The OAuth provider the SPA signs in with (an id from `GET /auth/providers`). */
export const SIGN_IN_PROVIDER = 'github'

/** At most one automatic sign-in redirect per tab within this window (loop guard). */
export const SIGN_IN_LOOP_WINDOW_MS = 60_000

const SIGN_IN_AT_KEY = 'appy.auth.sign-in-at'

/** The API endpoint that starts the OAuth flow and comes back to `next` (a path on the web origin). */
export function signInUrl(next: string): string {
  return appLink('api', `/auth/${SIGN_IN_PROVIDER}/login`, { next })
}

/**
 * Records an automatic sign-in redirect and reports whether it may go ahead. False when one
 * already happened within the window, or when storage is blocked (the guard cannot work, and a
 * redirect loop is worse than an error screen).
 */
export function claimSignInRedirect(now: number = Date.now()): boolean {
  try {
    const last = Number(window.sessionStorage.getItem(SIGN_IN_AT_KEY))
    if (Number.isFinite(last) && last > 0 && now - last < SIGN_IN_LOOP_WINDOW_MS)
      return false
    window.sessionStorage.setItem(SIGN_IN_AT_KEY, String(now))
    return true
  }
  catch {
    return false
  }
}

/**
 * Re-arms the guard once a session is established, so signing out and coming back within the
 * window still redirects to sign-in instead of showing the error screen.
 */
export function releaseSignInRedirect(): void {
  try {
    window.sessionStorage.removeItem(SIGN_IN_AT_KEY)
  }
  catch {
    // Blocked storage: claimSignInRedirect already refuses every redirect.
  }
}
