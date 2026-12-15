import { fileURLToPath, URL } from 'node:url'
import { appViteConfig } from '@appy/config/vite'
import vue from '@vitejs/plugin-vue'
import UnoCSS from 'unocss/vite'
import { mergeConfig } from 'vite'
import { defineConfig } from 'vitest/config'

// Port (WEB_PORT) and public URLs (PUBLIC_*) come from the root .env.
export default defineConfig(env => mergeConfig(appViteConfig('web', env), {
  // The SPA is served under /app/ on the shared origin (landing /, API /api/).
  base: '/app/',
  plugins: [vue(), UnoCSS()],
  resolve: {
    alias: { '~': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.ts'],
    passWithNoTests: true,
  },
}))
