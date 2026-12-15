<script setup lang="ts">
import { LOCALE_META } from '@appy/i18n'
import { useHead } from '@unhead/vue'
import { nextTick, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useLandingI18n } from './i18n'
import { isSamePage } from './lib/navigation'
import { siteName } from './lib/site'

const { m, locale } = useLandingI18n()

// The title template and `<html lang>` follow the active locale (getters).
useHead(() => ({
  titleTemplate: (title?: string) => (title ? `${title} · ${siteName(m())}` : siteName(m())),
  htmlAttrs: { lang: LOCALE_META[locale.value].htmlLang },
}))

const route = useRoute()

// After a client-side navigation to another page, move focus to its <main>, so keyboard and
// screen-reader users start in the new content. The router owns scrolling.
watch(() => route.path, async (path, previousPath) => {
  if (isSamePage(path, previousPath))
    return
  await nextTick()
  document.getElementById('main')?.focus({ preventScroll: true })
})
</script>

<template>
  <a
    href="#main"
    class="text-sm text-fg font-medium px-4 py-2 appy-focus rounded-md bg-bg left-4 top-4 absolute z-50 sr-only focus-visible:not-sr-only"
  >
    {{ m().common.skipToContent }}
  </a>
  <RouterView />
</template>
