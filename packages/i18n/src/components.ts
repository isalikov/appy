import type { VNodeArrayChildren } from 'vue'
import { defineComponent, h } from 'vue'

// Vite replaces this statically; without Vite it is simply false.
const isDev = (import.meta as unknown as { env?: { DEV?: boolean } }).env?.DEV === true

const TOKEN = /\{([A-Z_][\w-]*)\}/gi

/**
 * Renders a message with `{name}` tokens, each replaced by the slot of that name.
 * Text is never parsed as HTML. A token without a slot stays as text.
 */
export const I18nText = defineComponent({
  name: 'I18nText',
  props: {
    text: { type: String, required: true },
    tag: { type: String, default: 'span' },
  },
  setup(props, { slots }) {
    return () => {
      const children: VNodeArrayChildren = []
      let last = 0
      for (const match of props.text.matchAll(TOKEN)) {
        const [token, name = ''] = match
        const slot = slots[name]
        if (!slot) {
          if (isDev)
            console.warn(`[i18n] I18nText has no slot "${name}" for the message: ${props.text}`)
          continue
        }
        if (match.index > last)
          children.push(props.text.slice(last, match.index))
        children.push(...slot())
        last = match.index + token.length
      }
      if (last < props.text.length)
        children.push(props.text.slice(last))
      return h(props.tag, null, children)
    }
  },
})
