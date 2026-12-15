import type { LandingMessages } from '../i18n'

/** Site-wide values that are not copy. Copy (name, description) lives in the catalog (`seo`). */
export const SITE_ID = 'appy'

/** Name of the site, as the catalog spells it. */
export function siteName(m: LandingMessages): string {
  return m.seo.siteName
}
