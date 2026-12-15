import { fileURLToPath, URL } from 'node:url'
import { appViteConfig, rootEnv } from '@appy/config/vite'
import vue from '@vitejs/plugin-vue'
import UnoCSS from 'unocss/vite'
import { mergeConfig } from 'vite'
import { defineConfig } from 'vitest/config'
import { writeSitemap } from './build/sitemap.ts'

const OUT_DIR = fileURLToPath(new URL('./dist', import.meta.url))
const PUBLIC_DIR = fileURLToPath(new URL('./public', import.meta.url))

// Port (LANDING_PORT) and public URLs (PUBLIC_*) come from the root .env.
export default defineConfig((env) => {
  let pages: string[] = []
  return mergeConfig(appViteConfig('landing', env), {
    plugins: [vue(), UnoCSS()],
    resolve: {
      alias: { '~': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    ssgOptions: {
      script: 'async',
      formatting: 'minify',
      // `/404` must pre-render to `/404/index.html`: the Caddyfile serves it for unknown URLs.
      dirStyle: 'nested',
      // Every page has its own route (`src/routes.ts`); only the parameterised catch-all is left out.
      includedRoutes: (paths: string[]) => {
        pages = paths.filter(path => !path.includes(':'))
        return pages
      },
      onFinished: () => {
        const site = rootEnv(env.mode).PUBLIC_LANDING_URL
        if (!site)
          throw new Error('PUBLIC_LANDING_URL is not configured (see .env.example): the sitemap needs it')
        writeSitemap(OUT_DIR, site, pages, PUBLIC_DIR)
      },
    },
    test: {
      environment: 'jsdom',
      include: ['src/**/*.test.ts'],
      passWithNoTests: true,
    },
  })
})
