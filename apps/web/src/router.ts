import { nextTick } from 'vue'
import { createRouter, createWebHistory, START_LOCATION } from 'vue-router'
import { m } from '~/i18n'
import { setRouteTitle } from '~/lib/documentTitle'
import { elementForHash, focusElement, scrollToElement } from '~/lib/hashTarget'

declare module 'vue-router' {
  interface RouteMeta {
    /** Browser tab title, read when shown so it follows the UI language (" · Appy" is appended). */
    title?: () => string
  }
}

const RELOAD_FLAG = 'appy.chunk-reload'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: () => import('./pages/HomePage.vue'),
      meta: { title: () => m().home.title },
    },
    { path: '/:pathMatch(.*)*', redirect: { name: 'home' } },
  ],
  scrollBehavior(to, from, saved) {
    if (saved)
      return saved
    if (to.hash) {
      const target = elementForHash(to.hash)
      if (target) {
        scrollToElement(target, { crossPage: to.path !== from.path })
        return false
      }
    }
    return { top: 0 }
  },
})

router.afterEach((to, from) => {
  setRouteTitle(to.meta.title)
  // Move focus to the new page heading so assistive tech announces the navigation.
  // The first load keeps the browser's default focus.
  if (from === START_LOCATION)
    return
  void nextTick(() => {
    // A hash that names a focusable heading (`tabindex`) takes focus instead of the page heading.
    const target = to.hash ? elementForHash(to.hash) : null
    if (target?.hasAttribute('tabindex'))
      focusElement(target)
    else
      focusElement(document.querySelector<HTMLElement>('#main h1'))
  })
})

function isChunkLoadError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error)
  return /Failed to fetch dynamically imported module|error loading dynamically imported module|Importing a module script failed|Unable to preload CSS/i.test(message)
}

/** A deploy replaces hashed chunks: reload once to pick up the new build, never loop. */
router.onError((error, to) => {
  if (!isChunkLoadError(error))
    throw error
  try {
    if (window.sessionStorage.getItem(RELOAD_FLAG) === '1')
      throw error
    window.sessionStorage.setItem(RELOAD_FLAG, '1')
  }
  catch {
    // Storage unavailable: a reload could loop, so surface the error instead.
    throw error
  }
  window.location.assign(router.resolve(to.fullPath).href)
})

// A page that loaded fine proves the last reload worked: re-arm the guard.
router.isReady().then(() => {
  try {
    window.sessionStorage.removeItem(RELOAD_FLAG)
  }
  catch {
    // Ignore.
  }
}).catch(() => {})
