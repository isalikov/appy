/** Full-page navigation helpers, isolated so the stores stay free of `window`. */

/** Leaves the SPA without adding a history entry (the user must not "go back" into a dead gate). */
export function redirectTo(url: string): void {
  window.location.replace(url)
}

/** Current location inside the SPA's origin, path and query, e.g. `/app/settings?tab=keys`. */
export function currentPath(): string {
  return window.location.pathname + window.location.search
}
