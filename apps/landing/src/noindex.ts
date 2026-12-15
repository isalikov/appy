/**
 * Pre-rendered pages that must not be indexed: they get a noindex tag and stay out of the
 * sitemap. Plain TypeScript with no Vue imports, so `build/sitemap.ts` can load it in Node.
 */
export const NOINDEX_PATHS: readonly string[] = ['/404']
