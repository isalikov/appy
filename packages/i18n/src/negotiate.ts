import type { Locale } from './locales.ts'
import { DEFAULT_LOCALE, localeFromTag } from './locales.ts'

/** First supported primary subtag, in the browser's order. */
export function negotiateLocale(languages: readonly string[]): Locale | null {
  for (const tag of languages) {
    const locale = localeFromTag(tag)
    if (locale)
      return locale
  }
  return null
}

/** Stored choice, then browser languages, then English. */
export function detectLocale(input: { stored: Locale | null, languages: readonly string[] }): Locale {
  return input.stored ?? negotiateLocale(input.languages) ?? DEFAULT_LOCALE
}
