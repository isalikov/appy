import { fileURLToPath } from 'node:url'
import { appyUnoConfig } from '@appy/ui/unocss'
import { defineConfig } from 'unocss'

export default defineConfig(appyUnoConfig({
  // The shared preset lives in another package, outside this config's own watch list:
  // without this, a running dev server keeps serving the old tokens after the preset changes.
  configDeps: [fileURLToPath(new URL('../../packages/ui/src/unocss.ts', import.meta.url))],
}))
