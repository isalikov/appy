import { LOCALE_META, SITE_ROOT_LOCALE, splitLocalePath, SUPPORTED_LOCALES } from '@appy/i18n'
import { useHead } from '@unhead/vue'
import { useRoute } from 'vue-router'
import { useLandingI18n } from '../i18n'
import { siteName } from '../lib/site'
import { siteUrl } from '../lib/urls'

export interface PageHead {
  /** The page's own title: `App.vue` appends the site name. */
  readonly title: string
  readonly description: string
  /** schema.org objects about what the page shows. */
  readonly structuredData?: readonly object[]
  /** Keep the page out of search results and publish no canonical URL or language versions. */
  readonly noindex?: boolean
}

/** JSON in a `<script>`: a `<` must never close the tag or open a comment, so it is written as an escape. */
function jsonLd(data: object): string {
  return JSON.stringify(data).replace(/</g, '\\u003C')
}

/**
 * The head tags of a page: title, description, canonical URL, its language versions (`hreflang`),
 * Open Graph, Twitter card and JSON-LD. Call it once per page with a getter, so the tags follow the
 * language and the runtime config. `<html lang>` is set in `App.vue`. The path comes from the route
 * path only, never from the query or the hash.
 */
export function usePageHead(head: () => PageHead): void {
  const route = useRoute()
  const { m, locale } = useLandingI18n()

  useHead(() => {
    const { title, description, structuredData = [], noindex = false } = head()
    if (noindex) {
      return {
        title,
        meta: [
          { name: 'description', content: description },
          { name: 'robots', content: 'noindex' },
        ],
      }
    }
    const current = locale.value
    const { path } = splitLocalePath(route.path)
    const canonical = siteUrl(current, path)
    return {
      title,
      meta: [
        { name: 'description', content: description },
        { property: 'og:type', content: 'website' },
        { property: 'og:site_name', content: siteName(m()) },
        { property: 'og:title', content: title },
        { property: 'og:description', content: description },
        { property: 'og:url', content: canonical },
        { property: 'og:locale', content: LOCALE_META[current].ogLocale },
        ...SUPPORTED_LOCALES
          // An explicit boolean stops TypeScript from inferring a type
          // predicate, which narrows to `never` while only one locale ships.
          .filter((code): boolean => code !== current)
          .map(code => ({ property: 'og:locale:alternate', content: LOCALE_META[code].ogLocale })),
        { name: 'twitter:card', content: 'summary' },
        { name: 'twitter:title', content: title },
        { name: 'twitter:description', content: description },
      ],
      link: [
        { rel: 'canonical', href: canonical },
        ...SUPPORTED_LOCALES.map(code => ({ rel: 'alternate', hreflang: code, href: siteUrl(code, path) }) as const),
        { rel: 'alternate', hreflang: 'x-default', href: siteUrl(SITE_ROOT_LOCALE, path) },
      ],
      script: structuredData.map(data => ({ type: 'application/ld+json', textContent: jsonLd(data) }) as const),
    }
  })
}
