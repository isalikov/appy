import type { Locale } from '@appy/i18n'
import { appUrl } from '@appy/config'
import { localizedPath } from '@appy/i18n'

/** Absolute URL of a page of this site in a language: the canonical form, also in the sitemap. Call at render time: it needs the runtime config. */
export function siteUrl(locale: Locale, path: string): string {
  return `${appUrl('landing')}${localizedPath(locale, path)}`
}
