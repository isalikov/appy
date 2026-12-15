<script setup lang="ts">
import { storeToRefs } from 'pinia'
import { nextTick, onBeforeUnmount, onMounted, useTemplateRef, watch } from 'vue'
import { m } from '~/i18n'
import { useSessionStore } from '~/stores/session'

const session = useSessionStore()
const { status } = storeToRefs(session)

const retryButton = useTemplateRef<HTMLButtonElement>('retryButton')

// Screen readers hear the alert; keyboard users land on the way out of it.
watch(status, async (value) => {
  if (value !== 'error')
    return
  await nextTick()
  retryButton.value?.focus()
})

// Coming back through the bfcache shows the frozen "redirecting" state: check again.
function onPageShow(event: PageTransitionEvent): void {
  if (event.persisted && status.value === 'redirecting')
    void session.bootstrap()
}

onMounted(() => {
  window.addEventListener('pageshow', onPageShow)
  void session.bootstrap()
})

onBeforeUnmount(() => {
  window.removeEventListener('pageshow', onPageShow)
})
</script>

<template>
  <RouterView v-if="status === 'authenticated'" />

  <main v-else-if="status === 'error'" class="text-fg p-6 bg-bg grid place-items-center min-h-dvh">
    <div role="alert" class="text-center flex flex-col gap-4 max-w-sm items-center">
      <h1 class="text-xl tracking-tight font-semibold">
        {{ m().boot.errorTitle }}
      </h1>
      <p class="text-muted">
        {{ m().boot.errorBody }}
      </p>
      <button
        ref="retryButton"
        type="button"
        class="text-sm text-bg font-medium px-4 py-2 appy-focus rounded-md bg-primary cursor-pointer"
        @click="session.bootstrap()"
      >
        {{ m().common.tryAgain }}
      </button>
    </div>
  </main>

  <main v-else class="text-fg p-6 bg-bg grid place-items-center min-h-dvh">
    <p role="status" aria-busy="true" class="text-muted">
      {{ status === 'redirecting' ? m().boot.redirecting : m().common.loading }}
    </p>
  </main>
</template>
