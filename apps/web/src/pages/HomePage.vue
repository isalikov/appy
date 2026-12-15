<script setup lang="ts">
import { m } from '~/i18n'
</script>

<template>
  <main id="main" class="text-fg p-6 bg-bg grid place-items-center min-h-dvh">
    <div class="text-center flex flex-col gap-4 items-center">
      <h1 tabindex="-1" class="text-2xl tracking-tight font-semibold">
        {{ m().home.title }}
      </h1>
      <p class="text-muted">
        {{ m().home.hint }}
      </p>
    </div>
  </main>
</template>
