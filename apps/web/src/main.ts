import { detectLocale, provideI18n, readStoredLocale } from '@appy/i18n'
import { createPinia } from 'pinia'
import { createApp } from 'vue'
import App from './App.vue'
import { i18n } from './i18n'
import { installDocumentTitle } from './lib/documentTitle'
import { router } from './router'
import 'virtual:uno.css'

async function start(): Promise<void> {
  // The stored choice, then the browser's languages, then English. Also sets `<html lang>`.
  const detected = detectLocale({ stored: readStoredLocale(), languages: navigator.languages ?? [] })
  await i18n.setLocale(detected, { persist: false, source: 'boot' })
  installDocumentTitle()

  const app = createApp(App)
  provideI18n(app, i18n)
  app.use(createPinia())
  app.use(router)
  app.mount('#app')
}

void start()
