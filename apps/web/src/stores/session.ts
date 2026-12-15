import type { Schemas } from '@appy/api-client'
import { appLink } from '@appy/config'
import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '~/lib/api'
import { claimSignInRedirect, releaseSignInRedirect, signInUrl } from '~/lib/auth'
import { currentPath, redirectTo } from '~/lib/navigation'

export type SessionStatus = 'idle' | 'loading' | 'authenticated' | 'redirecting' | 'error'
export type LogoutStatus = 'idle' | 'pending' | 'error'

export const useSessionStore = defineStore('session', () => {
  const status = ref<SessionStatus>('idle')
  // `SessionUser` exists in the generated schema after `mise run api:openapi`.
  const user = ref<Schemas['SessionUser'] | null>(null)
  const logoutStatus = ref<LogoutStatus>('idle')

  let inflight: Promise<void> | null = null

  async function load(): Promise<void> {
    status.value = 'loading'
    // Captured before the request: the router may replace the URL while it is in flight.
    const path = currentPath()
    try {
      const { data, response } = await api.GET('/bootstrap')
      if (response.status === 200 && data) {
        user.value = data.user
        status.value = 'authenticated'
        releaseSignInRedirect()
      }
      else if (response.status === 401) {
        user.value = null
        if (claimSignInRedirect()) {
          status.value = 'redirecting'
          redirectTo(signInUrl(path))
        }
        else {
          // A sign-in just happened and the session is still refused: do not loop.
          status.value = 'error'
        }
      }
      else {
        status.value = 'error'
      }
    }
    catch {
      // Network failure or RefreshFailedError (the client could not renew the session): show the
      // error state with a retry rather than guessing the user is signed out.
      status.value = 'error'
    }
  }

  /** Resolves the current session. Concurrent calls share one request. */
  function bootstrap(): Promise<void> {
    inflight ??= load().finally(() => {
      inflight = null
    })
    return inflight
  }

  async function logout(): Promise<void> {
    if (logoutStatus.value === 'pending')
      return
    logoutStatus.value = 'pending'
    try {
      const { response } = await api.POST('/auth/logout')
      if (!response.ok) {
        logoutStatus.value = 'error'
        return
      }
      user.value = null
      status.value = 'redirecting'
      logoutStatus.value = 'idle'
      redirectTo(appLink('landing', '/'))
    }
    catch {
      logoutStatus.value = 'error'
    }
  }

  return { status, user, logoutStatus, bootstrap, logout }
})
