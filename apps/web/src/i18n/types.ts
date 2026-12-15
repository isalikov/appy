import type en from './messages/en'

/** The shape of every catalog: English is the schema, other languages `satisfies` it. */
export type WebMessages = typeof en
