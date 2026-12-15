import type { Locale } from '@appy/i18n'
import type { Component } from 'vue'
import type { RouteRecordRaw } from 'vue-router'
import { localizedPath, SUPPORTED_LOCALES } from '@appy/i18n'

declare module 'vue-router' {
  interface RouteMeta {
    /** The language of the page: one URL per page and language. */
    locale: Locale
  }
}

/** Pre-rendered pages that must stay out of search results and the sitemap (paths without a language prefix). */
export { NOINDEX_PATHS } from './noindex.ts'

/** The pages of the site, by path without the language prefix. */
const pages: readonly { path: string, load: () => Promise<{ default: Component }> }[] = [
  { path: '/', load: () => import('./pages/IndexPage.vue') },
  // The server answers every unknown URL with this page and status 404 (Caddyfile).
  { path: '/404', load: () => import('./pages/NotFoundPage.vue') },
]

function localeRoutes(locale: Locale): RouteRecordRaw[] {
  const prefix = localizedPath(locale, '/')
  return [
    ...pages.map(({ path, load }) => ({
      path: localizedPath(locale, path),
      component: load,
      meta: { locale },
    })),
    {
      path: prefix === '/' ? '/:rest(.*)*' : `${prefix}/:rest(.*)*`,
      component: () => import('./pages/NotFoundPage.vue'),
      meta: { locale },
    },
  ]
}

/** Every route without a parameter is pre-rendered to static HTML at build time. */
export const routes: RouteRecordRaw[] = SUPPORTED_LOCALES.flatMap(localeRoutes)
