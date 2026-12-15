import type { RouteLocationNormalized, RouteLocationNormalizedLoaded } from 'vue-router'
import { provideI18n, splitLocalePath } from '@appy/i18n'
import { ViteSSG } from 'vite-ssg'
import App from './App.vue'
import { createLandingI18n } from './i18n'
import { routes } from './routes'
import 'virtual:uno.css'

/** The language of a page is in its URL, for the pre-renderer and the browser alike. */
function initialPath(routePath: string | undefined): string {
  return import.meta.env.SSR ? routePath ?? '/' : window.location.pathname
}

/**
 * Runs in the browser only. Back restores the position, a hash link lands on its section (smooth
 * unless motion is reduced), everything else starts at the top.
 */
function scrollBehavior(
  to: RouteLocationNormalized,
  from: RouteLocationNormalizedLoaded,
  saved: { left: number, top: number } | null,
) {
  if (saved)
    return saved
  if (to.hash) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    return { el: to.hash, behavior: reduced || to.path !== from.path ? 'auto' as const : 'smooth' as const }
  }
  return { top: 0 }
}

export const createApp = ViteSSG(App, { routes, scrollBehavior }, async ({ app, router, routePath, isClient }) => {
  // One i18n instance per app: vite-ssg renders several pages (and languages) at the same time.
  const { locale } = splitLocalePath(initialPath(routePath))
  const i18n = createLandingI18n(locale)
  // Loads the catalog before the first render; on a load failure the page opens in the fallback language.
  await i18n.setLocale(locale, { persist: false, source: 'boot' })
  // While pre-rendering, the fallback would ship as the wrong-language page: fail the build.
  if (import.meta.env.SSR && i18n.locale.value !== locale)
    throw new Error(`[i18n] The "${locale}" catalog failed to load while pre-rendering ${routePath ?? '/'}`)
  provideI18n(app, i18n)

  // The texts of the next page are loaded before it opens, so nothing renders in the old language.
  router.beforeResolve(async (to) => {
    await i18n.setLocale(to.meta.locale, { persist: false })
  })

  if (isClient) {
    // A chunk failed to load: most often a release replaced the files this tab knows about. The
    // server has the page, so open it with a full load. On the first page there is nothing to
    // recover: its pre-rendered HTML stays readable.
    router.onError((error, to, from) => {
      if (from.matched.length === 0 || !isChunkLoadError(error))
        return
      console.error(`Could not open ${to.fullPath} in place, loading it from the server`, error)
      window.location.assign(to.fullPath)
    })
  }
})

function isChunkLoadError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error)
  return /Failed to fetch dynamically imported module|error loading dynamically imported module|Importing a module script failed|Unable to preload CSS/i.test(message)
}
