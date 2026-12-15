// Loaded natively by Node (landing vite config): erasable syntax, `.ts` extensions, no imports from `vue`.
import type { Locale } from './locales.ts'
import { DEFAULT_LOCALE, SUPPORTED_LOCALES } from './locales.ts'

/**
 * The public site (landing) has one URL per page and language: the root language lives at the
 * root (`/terms`), every other language under its code (`/es/terms`). With only English the
 * prefixed list is empty and every path is unprefixed.
 */
export const SITE_ROOT_LOCALE: Locale = DEFAULT_LOCALE

/** Languages of the site that live under a prefix. */
export const SITE_PREFIXED_LOCALES: readonly Locale[] = SUPPORTED_LOCALES.filter(locale => locale !== SITE_ROOT_LOCALE)

/** `/docs/` and `/docs` are the same page; the root stays `/`. */
function trimTrailingSlash(path: string): string {
  const trimmed = path.replace(/\/+$/, '')
  return trimmed === '' ? '/' : trimmed
}

/** Path of a site page in a language: with a second locale `es`, `('es', '/terms')` gives `/es/terms`, `('es', '/')` gives `/es`. */
export function localizedPath(locale: Locale, path: string): string {
  const page = trimTrailingSlash(path.startsWith('/') ? path : `/${path}`)
  if (locale === SITE_ROOT_LOCALE)
    return page
  return page === '/' ? `/${locale}` : `/${locale}${page}`
}

/** The inverse: the language of a site path and the path of the page without its prefix. */
export function splitLocalePath(path: string): { locale: Locale, path: string } {
  for (const locale of SITE_PREFIXED_LOCALES) {
    const prefix = `/${locale}`
    if (path === prefix || path.startsWith(`${prefix}/`))
      return { locale, path: trimTrailingSlash(path.slice(prefix.length)) }
  }
  return { locale: SITE_ROOT_LOCALE, path: trimTrailingSlash(path) }
}
