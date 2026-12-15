<script setup lang="ts">
import { appLink } from '@appy/config'
import { AppLogo } from '@appy/ui'
import { usePageHead } from '../composables/usePageHead'
import { useLandingI18n } from '../i18n'
import { organization, webSite } from '../lib/structuredData'

const { m, locale } = useLandingI18n()

usePageHead(() => ({
  title: m().seo.homeTitle,
  description: m().seo.homeDescription,
  structuredData: [organization(m(), locale.value), webSite(m(), locale.value)],
}))

// Cross-app links come from PUBLIC_*_URL, never from hard-coded hosts.
const openAppHref = appLink('web')
</script>

<template>
  <main id="main" tabindex="-1" class="text-fg p-6 outline-none bg-bg grid place-items-center min-h-dvh">
    <section class="text-center flex flex-col gap-5 max-w-xl items-center">
      <AppLogo size="lg" />
      <h1 class="text-3xl tracking-tight font-bold sm:text-5xl">
        {{ m().home.title }}
      </h1>
      <p class="text-lg text-muted">
        {{ m().home.lead }}
        {{ m().home.editHint }}
        <code class="font-mono">{{ 'apps/landing/src/pages/IndexPage.vue' }}</code>.
      </p>
      <a
        :href="openAppHref"
        class="text-white font-medium px-5 py-2.5 appy-focus rounded-lg bg-primary inline-flex gap-2 transition-opacity items-center hover:opacity-90"
      >
        {{ m().home.openApp }}
        <span class="i-lucide-arrow-right" aria-hidden="true" />
      </a>
    </section>
  </main>
</template>
