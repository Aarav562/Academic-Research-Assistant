import type { LinkKind } from './api'

/** Short names for labels. LINK_KINDS in api.ts has the ones that read as part of a sentence. Colours are in app.css. */
export const KIND_LABELS: Record<LinkKind, string> = {
  same_dataset: 'same dataset',
  compares_methods: 'compares methods',
  addresses_limitation: 'addresses limitation',
  supports: 'supports',
  contradicts: 'contradicts',
}

/** These say something about the target, so they get an arrow. The others hold both ways. */
export const DIRECTED: ReadonlySet<LinkKind> = new Set(['addresses_limitation', 'supports', 'contradicts'])
