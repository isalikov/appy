import type { WebMessages } from './types'
import { createI18n } from '@appy/i18n'
import en from './messages/en'

/**
 * The web app's one i18n instance. English is bundled; add other languages as lazy loaders.
 * Read messages at render time (`m().home.title`), never at module load, so a language change
 * re-renders in place.
 */
export const i18n = createI18n<WebMessages>({
  locale: 'en',
  fallback: en,
  loaders: {},
  documentLang: true,
})

/** The current catalog. Reactive: call it in templates, computeds and getters. */
export function m(): WebMessages {
  return i18n.m()
}

export type { WebMessages } from './types'
