import type { Locale } from '@appy/i18n'
import type { LandingMessages } from '../i18n'
import { LOCALE_META } from '@appy/i18n'
import { siteName } from './site'
import { siteUrl } from './urls'

/** schema.org objects about the site. Call them at render time: URLs need the runtime config. */

export function organization(m: LandingMessages, locale: Locale): object {
  return { '@context': 'https://schema.org', '@type': 'Organization', 'name': siteName(m), 'url': siteUrl(locale, '/') }
}

export function webSite(m: LandingMessages, locale: Locale): object {
  return {
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    'name': siteName(m),
    'url': siteUrl(locale, '/'),
    'description': m.seo.siteDescription,
    'inLanguage': LOCALE_META[locale].htmlLang,
  }
}
