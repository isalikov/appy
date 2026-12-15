import { shallowRef, watchEffect } from 'vue'
import { m } from '~/i18n'

const SEPARATOR = ' · '

const routeTitle = shallowRef<(() => string) | null>(null)

/** Called by the router after each navigation. */
export function setRouteTitle(title: (() => string) | undefined): void {
  routeTitle.value = title ?? null
}

/** "Page · Appy", or just the app name. Reads messages, so it follows a language change. */
function currentTitle(): string {
  const page = routeTitle.value?.().trim()
  return [page, m().common.appName].filter(Boolean).join(SEPARATOR)
}

/** Starts writing `document.title`. Call once, before mounting. */
export function installDocumentTitle(): () => void {
  return watchEffect(() => {
    document.title = currentTitle()
  })
}
