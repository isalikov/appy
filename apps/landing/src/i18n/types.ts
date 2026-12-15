import type en from './messages/en'

/** The shape of a landing catalog. English is the schema; every other language `satisfies` it. */
export type LandingMessages = typeof en
