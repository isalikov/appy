import { describe, expect, it, vi } from 'vitest'
import { createRefreshingFetch, RefreshFailedError } from './refresh'

const BASE = 'http://localhost:5170/api'

type Handler = (request: Request) => Response | Promise<Response>

function setup(handler: Handler) {
  const calls: Request[] = []
  const fake = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init)
    calls.push(request)
    return handler(request)
  }) as unknown as typeof fetch
  return { calls, fetcher: createRefreshingFetch(BASE, fake) }
}

const isRefresh = (r: Request) => new URL(r.url).pathname === '/api/auth/refresh'
const refreshCalls = (calls: Request[]) => calls.filter(isRefresh)

/** Handler: requests 401 until a refresh succeeds; refresh answers `refreshStatus`. */
function expiring(refreshStatus = 204) {
  let authorised = false
  return (r: Request) => {
    if (isRefresh(r)) {
      authorised = refreshStatus < 300
      return new Response(null, { status: refreshStatus })
    }
    return authorised ? Response.json({ ok: true }) : new Response('expired', { status: 401 })
  }
}

describe('createRefreshingFetch', () => {
  it('refreshes once and retries once, preserving method and body', async () => {
    const { calls, fetcher } = setup(expiring())
    const res = await fetcher(`${BASE}/things`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ a: 1 }),
    })
    expect(res.status).toBe(200)
    expect(calls.map(c => `${c.method} ${new URL(c.url).pathname}`)).toEqual([
      'POST /api/things',
      'POST /api/auth/refresh',
      'POST /api/things',
    ])
    expect(await calls[2]?.text()).toBe('{"a":1}')
  })

  it('shares a single refresh between concurrent 401s', async () => {
    let release!: () => void
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    let authorised = false
    const { calls, fetcher } = setup(async (r) => {
      if (isRefresh(r)) {
        await gate
        authorised = true
        return new Response(null, { status: 204 })
      }
      return authorised ? Response.json({}) : new Response(null, { status: 401 })
    })
    const pending = Promise.all(Array.from({ length: 5 }, (_, i) => fetcher(`${BASE}/r${i}`)))
    await vi.waitFor(() => expect(refreshCalls(calls)).toHaveLength(1))
    release()
    const results = await pending
    expect(results.map(r => r.status)).toEqual([200, 200, 200, 200, 200])
    expect(refreshCalls(calls)).toHaveLength(1)
  })

  it('throws RefreshFailedError unless the refresh itself answers 401', async () => {
    const failed = setup(expiring(503))
    await expect(failed.fetcher(`${BASE}/bootstrap`)).rejects.toBeInstanceOf(RefreshFailedError)

    const rejected = setup(expiring(401))
    const res = await rejected.fetcher(`${BASE}/bootstrap`)
    expect(res.status).toBe(401)
  })
})
