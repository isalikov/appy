/** Thrown when the session could not be refreshed for a reason other than an expired refresh token. */
export class RefreshFailedError extends Error {
  override name = 'RefreshFailedError'

  constructor(message = 'Session refresh failed', options?: ErrorOptions) {
    super(message, options)
  }
}

function pathOf(url: string): string {
  return new URL(url, 'http://localhost').pathname
}

/**
 * Wrap `baseFetch` so an expired access token is renewed transparently.
 *
 * - Requests under `{basePath}/auth/` pass through untouched and never trigger a refresh.
 * - On a 401 from any other request, `POST {baseUrl}/auth/refresh` is sent once (shared by all
 *   concurrent requests) and the original request is replayed once. A second 401 is returned as is.
 * - A 401 from the refresh call returns the original 401 (the user is signed out).
 * - Any other refresh status, or a network error, throws {@link RefreshFailedError}.
 */
export function createRefreshingFetch(baseUrl: string, baseFetch: typeof fetch): typeof fetch {
  const base = baseUrl.replace(/\/+$/, '')
  const authPrefix = `${pathOf(base).replace(/\/+$/, '')}/auth/`
  const refreshUrl = `${base}/auth/refresh`
  let inflight: Promise<boolean> | null = null

  /** Resolves true when the session was renewed, false when the refresh token is invalid. */
  async function performRefresh(): Promise<boolean> {
    let response: Response
    try {
      response = await baseFetch(new Request(refreshUrl, { method: 'POST', credentials: 'include' }))
    }
    catch (cause) {
      throw new RefreshFailedError('Session refresh failed: network error', { cause })
    }
    await response.body?.cancel().catch(() => {})
    if (response.ok)
      return true
    if (response.status === 401)
      return false
    throw new RefreshFailedError(`Session refresh failed: unexpected status ${response.status}`)
  }

  function refresh(): Promise<boolean> {
    inflight ??= performRefresh().finally(() => {
      inflight = null
    })
    return inflight
  }

  return async (input, init) => {
    const request = new Request(input, { ...init, credentials: 'include' })
    if (pathOf(request.url).startsWith(authPrefix))
      return baseFetch(request)

    // Clone before sending: the original's body is consumed by the first attempt.
    const replay = request.clone()
    const response = await baseFetch(request)
    if (response.status !== 401)
      return response

    if (!await refresh())
      return response

    await response.body?.cancel().catch(() => {})
    return baseFetch(replay)
  }
}
