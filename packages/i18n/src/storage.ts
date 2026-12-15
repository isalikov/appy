import type { Locale } from './locales.ts'
import { isLocale } from './locales.ts'

/** Default key; apps pass their own through `createI18n({ storageKey })`. Landing and web share one origin, so they share the key. */
export const DEFAULT_LOCALE_STORAGE_KEY = 'appy.locale'

/** The explicit choice, or null when there is none or storage is blocked. */
export function readStoredLocale(key: string = DEFAULT_LOCALE_STORAGE_KEY): Locale | null {
  if (typeof window === 'undefined')
    return null
  try {
    const value = window.localStorage.getItem(key)
    return isLocale(value) ? value : null
  }
  catch {
    return null
  }
}

/** Stores an explicit choice. Nothing is sent to the server. */
export function writeLocaleChoice(locale: Locale, key: string = DEFAULT_LOCALE_STORAGE_KEY): void {
  if (typeof window === 'undefined')
    return
  try {
    window.localStorage.setItem(key, locale)
  }
  catch {
    // Blocked or full: the choice lasts until the page is closed.
  }
}
