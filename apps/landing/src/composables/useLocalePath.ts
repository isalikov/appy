import type { Locale } from '@appy/i18n'
import { localizedPath } from '@appy/i18n'
import { useLandingI18n } from '../i18n'

/** Path of a page in a language, with its hash: `('en', '/#features')`. */
export function sitePath(locale: Locale, target: string): string {
  const hashAt = target.indexOf('#')
  const path = hashAt === -1 ? target : target.slice(0, hashAt)
  return `${localizedPath(locale, path)}${hashAt === -1 ? '' : target.slice(hashAt)}`
}

/** Builds the path of a page in the language of the current page. Every internal link goes through it. Call at render time. */
export function useLocalePath(): (target: string) => string {
  const { locale } = useLandingI18n()
  return target => sitePath(locale.value, target)
}
