import type { I18n, Locale } from '@appy/i18n'
import type { LandingMessages } from './types'
import { createI18n, SITE_ROOT_LOCALE, useI18n } from '@appy/i18n'
import en from './messages/en'

export type { LandingMessages }
export type LandingI18n = I18n<LandingMessages>

/** English is bundled. Add a lazy loader per extra language: `fr: () => import('./messages/fr')`. */
const loaders: Readonly<Partial<Record<Locale, () => Promise<{ default: LandingMessages }>>>> = {}

/**
 * One instance per app: vite-ssg renders several pages at once, each in its own language, so the
 * landing has no module-level locale and no module-level message reads. The URL decides the
 * language, so a choice made in another tab does not change this page. `<html lang>` is owned by
 * `useHead`, and formats stay deterministic for the pre-rendered HTML.
 */
export function createLandingI18n(locale: Locale): LandingI18n {
  return createI18n<LandingMessages>({
    locale,
    fallback: en,
    fallbackLocale: SITE_ROOT_LOCALE,
    loaders,
    documentLang: false,
    regionalFormats: false,
    syncAcrossTabs: false,
  })
}

/** The instance of the current app (provided in `main.ts`). */
export function useLandingI18n(): LandingI18n {
  return useI18n<LandingMessages>()
}
