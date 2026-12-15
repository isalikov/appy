// Loaded natively by Node (landing vite config): erasable syntax, `.ts` extensions, no imports from `vue`.

/**
 * Adding a language:
 * 1. append its code here and add its `LOCALE_META` entry (the types then demand it);
 * 2. add a catalog per app (`src/i18n/messages/<code>/`) and register it as a loader;
 * 3. for the landing, add the Caddy block and prefix route (see `paths.ts`).
 */
export const SUPPORTED_LOCALES = ['en'] as const
export type Locale = (typeof SUPPORTED_LOCALES)[number]
export const DEFAULT_LOCALE: Locale = 'en'

export interface LocaleMeta {
  /** Name of the language in that language, shown in a switcher. */
  readonly nativeName: string
  readonly englishName: string
  /** `<html lang>` and `hreflang`. */
  readonly htmlLang: string
  /** BCP 47 tag for `Intl`. */
  readonly intlTag: string
  /** Open Graph `og:locale`. */
  readonly ogLocale: string
  /** CLDR plural categories of the language; `other` is always required. Drives `PluralForms`. */
  readonly pluralCategories: readonly Intl.LDMLPluralRule[]
}

export const LOCALE_META = {
  en: {
    nativeName: 'English',
    englishName: 'English',
    htmlLang: 'en',
    intlTag: 'en-US',
    ogLocale: 'en_US',
    pluralCategories: ['one', 'other'],
  },
} as const satisfies Record<Locale, LocaleMeta>

export function isLocale(value: unknown): value is Locale {
  return typeof value === 'string' && (SUPPORTED_LOCALES as readonly string[]).includes(value)
}

/** Locale of a language tag by its primary subtag: `en-GB` and `EN_us` give `en`. */
export function localeFromTag(tag: string | null | undefined): Locale | null {
  if (!tag)
    return null
  const primary = tag.trim().split(/[-_]/, 1)[0]?.toLowerCase()
  return isLocale(primary) ? primary : null
}
