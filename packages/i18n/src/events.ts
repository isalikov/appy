import type { Locale } from './locales.ts'

export const LOCALE_CHANGE_EVENT = 'appy:locale-change'

/** `detail` of the `CustomEvent` dispatched on `window` after the text switched (never on boot). */
export interface LocaleChangeDetail {
  readonly locale: Locale
  readonly previous: Locale
  readonly source: 'user' | 'storage' | 'reconcile'
}
