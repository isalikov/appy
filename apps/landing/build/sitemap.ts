import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { SUPPORTED_LOCALES } from '@appy/i18n/locales'
import { localizedPath, SITE_ROOT_LOCALE, splitLocalePath } from '@appy/i18n/paths'
import { NOINDEX_PATHS } from '../src/noindex.ts'

const NOINDEX: ReadonlySet<string> = new Set(NOINDEX_PATHS)

const SITEMAP_LINE = /^Sitemap:.*$/gim

/**
 * Writes `sitemap.xml` with every indexable page in every language, each with links to its other
 * versions, and rewrites `robots.txt` from the public template so it points at the sitemap.
 * Idempotent: every build starts from `public/robots.txt` and replaces any `Sitemap:` line, so a
 * rebuild never leaves two. `site` is the public URL of the landing as configured; in a container
 * build it is the Caddy placeholder, which the Caddyfile renders in both files.
 */
export function writeSitemap(outDir: string, site: string, routes: readonly string[], publicDir: string): void {
  const origin = site.replace(/\/+$/, '')
  const pages = new Set(routes.map(route => splitLocalePath(route).path).filter(path => !NOINDEX.has(path)))
  const urls = [...pages].flatMap((path) => {
    const alternates = [
      ...SUPPORTED_LOCALES.map(code => [code, localizedPath(code, path)] as const),
      ['x-default', localizedPath(SITE_ROOT_LOCALE, path)] as const,
    ].map(([code, href]) => `    <xhtml:link rel="alternate" hreflang="${code}" href="${origin}${href}"/>`)
    return SUPPORTED_LOCALES.map(code => [
      '  <url>',
      `    <loc>${origin}${localizedPath(code, path)}</loc>`,
      ...alternates,
      '  </url>',
    ].join('\n'))
  })
  writeFileSync(join(outDir, 'sitemap.xml'), [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ...urls,
    '</urlset>',
    '',
  ].join('\n'))

  const template = readFileSync(join(publicDir, 'robots.txt'), 'utf8').replace(SITEMAP_LINE, '').trimEnd()
  writeFileSync(join(outDir, 'robots.txt'), `${template}\n\nSitemap: ${origin}/sitemap.xml\n`)
}
