import type { Locale } from './locales.ts'
import { LOCALE_META } from './locales.ts'

type CategoriesOf<L extends Locale> = (typeof LOCALE_META)[L]['pluralCategories'][number]

/** The forms a locale needs, derived from its `pluralCategories` in `LOCALE_META`. */
export type PluralForms<L extends Locale> = Record<CategoriesOf<L>, string> & { other: string }

const rulesCache = new Map<string, Intl.PluralRules>()
const numberCache = new Map<string, Intl.NumberFormat>()

function rulesFor(tag: string): Intl.PluralRules {
  let rules = rulesCache.get(tag)
  if (!rules) {
    rules = new Intl.PluralRules(tag)
    rulesCache.set(tag, rules)
  }
  return rules
}

function numberFormatFor(tag: string): Intl.NumberFormat {
  let format = numberCache.get(tag)
  if (!format) {
    format = new Intl.NumberFormat(tag)
    numberCache.set(tag, format)
  }
  return format
}

/** Picks the form for `count` and replaces `#` with the count formatted for the locale. */
export function plural<L extends Locale>(locale: L, count: number, forms: PluralForms<L>): string {
  const { intlTag } = LOCALE_META[locale]
  const available = forms as Partial<Record<Intl.LDMLPluralRule, string>> & { other: string }
  const template = available[rulesFor(intlTag).select(count)] ?? available.other
  const formatted = numberFormatFor(intlTag).format(count)
  return template.replaceAll('#', () => formatted)
}
