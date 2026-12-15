import { splitLocalePath } from '@appy/i18n'

/** Two paths of one page, possibly in different languages. */
export function isSamePage(path: string, other: string): boolean {
  return splitLocalePath(path).path === splitLocalePath(other).path
}
