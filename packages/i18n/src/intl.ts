import type { Locale } from './locales.ts'
import { LOCALE_META } from './locales.ts'

/**
 * Tag for `Intl`: the UI language with the region of the first browser language in the same
 * language (`es-MX` for a Mexican browser), else the default tag of the locale.
 * Pass no `languages` for a deterministic result (SSG).
 */
export function intlLocale(locale: Locale, languages: readonly string[] = []): string {
  for (const tag of languages) {
    const parts = tag.trim().replace(/_/g, '-').split('-')
    if (parts[0]?.toLowerCase() !== locale)
      continue
    const region = parts.slice(1).find(part => /^(?:[a-z]{2}|\d{3})$/i.test(part))
    if (!region)
      continue
    try {
      const canonical = Intl.getCanonicalLocales(`${locale}-${region.toUpperCase()}`)[0]
      if (canonical)
        return canonical
    }
    catch {
      continue
    }
  }
  return LOCALE_META[locale].intlTag
}
