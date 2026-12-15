import antfu from '@antfu/eslint-config'

// Text that never changes between languages, as `vue/no-bare-strings-in-template` allowlist entries.
// A string wrapped in slashes is a regular expression; the rule removes every match before it decides
// whether anything is left over, so each pattern is anchored on word boundaries and only whole terms vanish.
// Code fragments in a template (paths, file names) are string literals in a mustache, `{{ '/v1/keys' }}`,
// which the rule does not check: they are code, not copy.
const STAYS_ENGLISH = [
  // Product, vendor and protocol names
  '/\\b(?:Appy|GitHub|API|MCP)\\b/',
  // Digits
  '/\\d+/',
]

export default antfu({
  vue: true,
  typescript: true,
  unocss: true,
  ignores: [
    'apps/api/**',
    'apps/cli/**',
    'target/**',
    'packages/api-client/src/schema.d.ts',
    'packages/api-client/openapi.json',
    '.claude/skills/**',
  ],
}, {
  // Links inside a sentence. A line break between the tag and its text renders as a space, underlined and in
  // front of the punctuation that follows, so these stay on one line like the native inline elements.
  name: 'appy/inline-links',
  files: ['**/*.vue'],
  rules: {
    'vue/singleline-html-element-content-newline': ['error', { externalIgnores: ['RouterLink'] }],
  },
}, {
  // Every word a person reads in the two apps comes from a catalog.
  name: 'appy/i18n-bare-strings',
  files: ['apps/web/**/*.vue', 'apps/landing/**/*.vue'],
  rules: {
    'vue/no-bare-strings-in-template': ['error', {
      allowlist: [
        // The rule's defaults: punctuation and separators
        '(',
        ')',
        ',',
        '.',
        '&',
        '+',
        '-',
        '=',
        '*',
        '/',
        '#',
        '%',
        '!',
        '?',
        ':',
        '[',
        ']',
        '{',
        '}',
        '<',
        '>',
        '·',
        '•',
        '‐',
        '–',
        '—',
        '−',
        '|',
        // More symbols: arrows, key caps, ellipsis, quotes and the like
        ';',
        '@',
        '~',
        '_',
        '"',
        '\'',
        '…',
        '→',
        '←',
        '↑',
        '↓',
        '⌘',
        '⌥',
        '⇧',
        '×',
        '±',
        '©',
        ...STAYS_ENGLISH,
      ],
      attributes: {
        '/.+/': [
          'title',
          'label',
          'placeholder',
          'description',
          'legend',
          'eyebrow',
          'hint',
          'aria-label',
          'aria-description',
          'aria-placeholder',
          'aria-roledescription',
          'aria-valuetext',
          'alt',
        ],
      },
    }],
  },
})
