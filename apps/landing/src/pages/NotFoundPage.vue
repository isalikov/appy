<script setup lang="ts">
import { useLocalePath } from '../composables/useLocalePath'
import { usePageHead } from '../composables/usePageHead'
import { useLandingI18n } from '../i18n'

/** An unknown address. The server answers it with this page and the status 404 (`Caddyfile`). */
const { m } = useLandingI18n()
const localePath = useLocalePath()

usePageHead(() => ({
  title: m().seo.notFoundTitle,
  description: m().seo.notFoundDescription,
  noindex: true,
}))
</script>

<template>
  <main id="main" tabindex="-1" class="text-fg p-6 outline-none bg-bg grid place-items-center min-h-dvh">
    <section class="text-center flex flex-col gap-4 max-w-xl items-center">
      <h1 class="text-3xl tracking-tight font-bold sm:text-5xl">
        {{ m().notFound.title }}
      </h1>
      <p class="text-lg text-muted">
        {{ m().notFound.lead }}
      </p>
      <RouterLink :to="localePath('/')" class="text-primary font-medium appy-focus rounded-md underline">
        {{ m().notFound.backHome }}
      </RouterLink>
    </section>
  </main>
</template>
