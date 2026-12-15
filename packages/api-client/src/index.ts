import type { components, paths } from './schema'
import createClient from 'openapi-fetch'
import { createRefreshingFetch } from './refresh'

export { RefreshFailedError } from './refresh'
export type { components, paths } from './schema'

export type Schemas = components['schemas']

export interface ApiClientOptions {
  /** Headers sent with every request. */
  headers?: HeadersInit
  /** Underlying fetch implementation (defaults to `globalThis.fetch`); mainly for tests. */
  fetch?: typeof globalThis.fetch
}

/**
 * Typed client for the Appy API. Types are generated from the API's OpenAPI
 * schema: run `mise run api:openapi` after changing any route or model.
 *
 * Auth cookies are httpOnly, so every request is sent with `credentials: 'include'`. A 401 caused
 * by an expired access token triggers one shared `POST /auth/refresh` and a single retry of the
 * request (see `refresh.ts`). The retry replays a clone of the request, so streamed request
 * bodies (`ReadableStream`) cannot be replayed: send JSON, `FormData` or other buffered bodies.
 */
export function createApiClient(baseUrl: string, options: ApiClientOptions = {}) {
  const baseFetch = options.fetch ?? ((input, init) => globalThis.fetch(input, init))
  return createClient<paths>({
    baseUrl,
    ...(options.headers === undefined ? {} : { headers: options.headers as Record<string, string> }),
    credentials: 'include',
    fetch: createRefreshingFetch(baseUrl, baseFetch),
  })
}

export type ApiClient = ReturnType<typeof createApiClient>
