import type { App, InjectionKey, Ref } from 'vue'
import type { LocaleChangeDetail } from './events.ts'
import type { Locale } from './locales.ts'
import { inject, nextTick, shallowRef } from 'vue'
import { LOCALE_CHANGE_EVENT } from './events.ts'
import { intlLocale as resolveIntlLocale } from './intl.ts'
import { DEFAULT_LOCALE, isLocale, LOCALE_META } from './locales.ts'
import { DEFAULT_LOCALE_STORAGE_KEY, writeLocaleChoice } from './storage.ts'

export interface I18nOptions<C> {
  /** Initial locale. For anything but `fallbackLocale`, call `setLocale` once to load its catalog. */
  readonly locale: Locale
  /** The bundled catalog: shown when another one is missing or fails to load on boot. */
  readonly fallback: C
  /** Language of the bundled catalog. Default: English. */
  readonly fallbackLocale?: Locale
  /** The other languages, loaded on demand. */
  readonly loaders: Readonly<Partial<Record<Locale, () => Promise<{ default: C }>>>>
  /** Keep `<html lang>` in step (web). The landing leaves it to `useHead`. */
  readonly documentLang?: boolean
  /** Use the browser region for `intlLocale()` (web). The landing stays deterministic for SSG. */
  readonly regionalFormats?: boolean
  /** Follow choices made in other tabs. Default: on in the browser. */
  readonly syncAcrossTabs?: boolean
  /** localStorage key of the explicit choice. Default: `DEFAULT_LOCALE_STORAGE_KEY` (`appy.locale`). */
  readonly storageKey?: string
}

export interface SetLocaleOptions {
  readonly persist?: boolean
  readonly source?: 'boot' | 'user' | 'storage' | 'reconcile'
}

export interface I18n<C> {
  readonly locale: Readonly<Ref<Locale>>
  /** Reactive read of the current catalog; honours `withLocale`. */
  m: () => C
  setLocale: (next: Locale, options?: SetLocaleOptions) => Promise<void>
  /** Synchronous, non-reactive override: reads inside `fn` use the given catalog. Safe when nested. */
  withLocale: <T>(locale: Locale, fn: () => T) => T
  intlLocale: () => string
}

export class LocaleLoadError extends Error {
  readonly locale: Locale

  constructor(locale: Locale, cause?: unknown) {
    super(`Could not load the "${locale}" catalog`, cause === undefined ? undefined : { cause })
    this.name = 'LocaleLoadError'
    this.locale = locale
  }
}

// Starts the cross-tab listener of an instance; provideI18n ties its disposal to the app.
const syncStarters = new WeakMap<object, () => () => void>()

const I18N_KEY: InjectionKey<I18n<unknown>> = Symbol('appy.i18n')

export function createI18n<C>(options: I18nOptions<C>): I18n<C> {
  const locale = shallowRef<Locale>(options.locale)
  const fallbackLocale = options.fallbackLocale ?? DEFAULT_LOCALE
  const storageKey = options.storageKey ?? DEFAULT_LOCALE_STORAGE_KEY
  const catalogs = new Map<Locale, C>([[fallbackLocale, options.fallback]])
  const loading = new Map<Locale, Promise<C>>()
  let override: Locale | null = null
  let latestRequest = 0

  function loadCatalog(target: Locale): Promise<C> {
    const ready = catalogs.get(target)
    if (ready !== undefined)
      return Promise.resolve(ready)
    const inFlight = loading.get(target)
    if (inFlight)
      return inFlight
    const loader = options.loaders[target]
    const request = (async () => {
      try {
        if (!loader)
          throw new Error('The app has no loader for this language')
        const module = await loader()
        if (module?.default === undefined)
          throw new Error('The catalog module has no default export')
        catalogs.set(target, module.default)
        return module.default
      }
      catch (error) {
        throw new LocaleLoadError(target, error)
      }
      finally {
        loading.delete(target)
      }
    })()
    loading.set(target, request)
    return request
  }

  function m(): C {
    if (override !== null)
      return catalogs.get(override) ?? options.fallback
    return catalogs.get(locale.value) ?? options.fallback
  }

  function withLocale<T>(target: Locale, fn: () => T): T {
    const previous = override
    override = target
    try {
      return fn()
    }
    finally {
      override = previous
    }
  }

  function intlLocale(): string {
    const active = override ?? locale.value
    const languages = options.regionalFormats === true && typeof navigator !== 'undefined' ? navigator.languages : []
    return resolveIntlLocale(active, languages)
  }

  async function setLocale(next: Locale, setOptions: SetLocaleOptions = {}): Promise<void> {
    const source = setOptions.source ?? 'user'
    const persist = setOptions.persist ?? true
    const request = ++latestRequest
    let target = next
    try {
      await loadCatalog(next)
    }
    catch (error) {
      // A newer call superseded this one: its outcome no longer matters, so it neither applies nor fails.
      if (request !== latestRequest)
        return
      if (source !== 'boot')
        throw error
      // The page must still open: use the bundled language.

      console.error(`[i18n] Falling back to "${fallbackLocale}" on boot`, error)
      target = fallbackLocale
    }
    // A newer call won the race while the catalog loaded.
    if (request !== latestRequest)
      return

    const previous = locale.value
    locale.value = target
    if (options.documentLang === true && typeof document !== 'undefined')
      document.documentElement.lang = LOCALE_META[target].htmlLang
    if (persist && target === next)
      writeLocaleChoice(target, storageKey)

    if (source !== 'boot' && target !== previous && typeof window !== 'undefined') {
      // Listeners see the new text in the DOM.
      await nextTick()
      const detail: LocaleChangeDetail = { locale: target, previous, source }
      window.dispatchEvent(new CustomEvent<LocaleChangeDetail>(LOCALE_CHANGE_EVENT, { detail }))
    }
  }

  const i18n: I18n<C> = { locale, m, setLocale, withLocale, intlLocale }

  if (options.syncAcrossTabs ?? typeof window !== 'undefined') {
    let stop: (() => void) | null = null
    syncStarters.set(i18n, () => {
      if (stop || typeof window === 'undefined')
        return stop ?? (() => {})
      const onStorage = (event: StorageEvent): void => {
        if (event.key !== storageKey || !isLocale(event.newValue) || event.newValue === locale.value)
          return
        setLocale(event.newValue, { persist: false, source: 'storage' }).catch((error: unknown) => {
          console.error('[i18n] Could not follow the language chosen in another tab', error)
        })
      }
      window.addEventListener('storage', onStorage)
      stop = () => {
        window.removeEventListener('storage', onStorage)
        stop = null
      }
      return stop
    })
  }

  return i18n
}

/** Provides the instance to the app and, when enabled, follows other tabs until the app unmounts. */
export function provideI18n<C>(app: App, i18n: I18n<C>): void {
  app.provide(I18N_KEY, i18n as I18n<unknown>)
  const start = syncStarters.get(i18n)
  if (start)
    app.onUnmount(start())
}

export function useI18n<C>(): I18n<C> {
  const i18n = inject(I18N_KEY, null)
  if (!i18n)
    throw new Error('useI18n() was called without i18n: call provideI18n(app, i18n) before mounting')
  return i18n as I18n<C>
}
