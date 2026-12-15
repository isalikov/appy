/** Scrolling and focus helpers for links with a hash. Browser APIs are used only inside functions. */

function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/** The element a URL hash points at, or null. Tolerates malformed escapes. */
export function elementForHash(hash: string): HTMLElement | null {
  const raw = hash.replace(/^#/, '')
  if (raw === '')
    return null
  try {
    return document.getElementById(decodeURIComponent(raw))
  }
  catch {
    return document.getElementById(raw)
  }
}

/**
 * Scrolls an element to the top of the viewport, honouring `scroll-margin`. Smooth only when the
 * user has not asked for reduced motion and the jump stays on the page.
 */
export function scrollToElement(element: HTMLElement, options: { crossPage: boolean }): void {
  element.scrollIntoView({ block: 'start', behavior: options.crossPage || prefersReducedMotion() ? 'auto' : 'smooth' })
}

/** Focuses a heading or landmark without scrolling (the caller scrolls). Needs `tabindex="-1"`. */
export function focusElement(element: HTMLElement | null): void {
  element?.focus({ preventScroll: true })
}
