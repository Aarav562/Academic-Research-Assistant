import type { Citation } from './api'
import { citeMarkers } from './citeMarkers'
import { byAge } from './dates'
import { applyEvent } from './draft'
import { inPlace, labelWidth, layoutGraph, linkCurve, NODE } from './graphLayout'
import { matches } from './search'
import { describeStep, progress, traceSteps, traceSummary, written } from './steps'
import { budgetLine, duration, outOfQuestions, percent } from './usage'
import { springStep } from './useSprings'
import { mergeCitations } from './workspace'

const text = (value: string) => ({ type: 'text', value })

test('only markers that have a citation become links', () => {
  const tree = { type: 'root', children: [{ type: 'paragraph', children: [text('Low rank [1], see [12].')] }] }
  citeMarkers({ markers: new Set(['1']) })(tree)
  expect(tree.children[0]!.children).toEqual([
    text('Low rank '), { type: 'link', url: '#cite-1', children: [text('1')] }, text(', see '), text('[12]'), text('.'),
  ])
})

test('in a draft every marker is marked, as citations are not known yet', () => {
  const tree: { type: string; children: { type: string; url?: string }[] } = { type: 'paragraph', children: [text('Low rank [1], see [12].')] }
  citeMarkers({ all: true })(tree)
  expect(tree.children.filter((n) => n.type === 'link').map((n) => n.url)).toEqual(['#cite-1', '#cite-12'])
})

test('a draft grows by the words added, and starts again when the text does', () => {
  let draft = applyEvent({ steps: [], text: '' }, { steps: ['✓ Understood question'] })
  draft = applyEvent(draft, { text: 'Low' })
  draft = applyEvent(draft, { more: '-rank [1].' })
  expect(draft).toEqual({ steps: ['✓ Understood question'], text: 'Low-rank [1].' })
  expect(applyEvent(draft, { text: 'Again' }).text).toBe('Again')
  expect(written(['✓ Understood question'])).toBe(false)
  expect(written(['✓ Understood question', '✓ Generated grounded answer'])).toBe(true)
})

test('links and code in an answer are left alone', () => {
  const children = [{ type: 'link', url: 'https://example.org', children: [text('[1]')] }, { type: 'inlineCode', value: 'a[1]' }]
  const tree = { type: 'paragraph', children: structuredClone(children) }
  citeMarkers({ markers: new Set(['1']) })(tree)
  expect(tree.children).toEqual(children)
})

test('steps are reworded, and unknown ones lose only their decoration', () => {
  expect(describeStep('🧭 Classified task as `calculator`')).toBe('Chose to calculate')
  expect(describeStep('📚 Retrieved 1 relevant passages')).toBe('Found 1 passage')
  expect(describeStep('✨ Did `something` new')).toBe('Did something new')
  expect(describeStep('↻ Searched again as: "LoRA rank"')).toBe('Found nothing relevant, so searched again for “LoRA rank”')
  expect(describeStep('⚠ Checked citations: 1 of 4 cited statements not backed by the papers'))
    .toBe('Checked the citations: 1 of 4 cited statements not backed by the papers')
})

test('the waiting line follows the last finished step', () => {
  expect(progress([], 2)).toBe('Reading the question')
  expect(progress(['Classified task as `search_research_papers`'], 2)).toBe('Searching 2 papers')
  expect(progress(['Classified task as `search_research_papers`', 'Retrieved 6 relevant passages'], 2)).toBe('Writing the answer')
  expect(progress(['Classified task as `search_research_papers`', 'Retrieved 6 relevant passages', '✓ Generated grounded answer'], 2)).toBe('Checking the citations')
  expect(progress(['Classified task as `direct_llm`', '✓ Generated grounded answer'], 2)).toBe('Saving the answer')
  expect(progress(['Classified task as `search_research_papers`', '✓ Generated grounded answer', '✓ Checked citations: 2 of 2 cited statements backed by the papers'], 2)).toBe('Saving the answer')
})

test('the same passage is attached to a note once', () => {
  const cite = (id: string, page: number) => ({ id, page, excerpt: 'x', paper: { id: 'p' } }) as Citation
  expect(mergeCitations([cite('a', 1)], [cite('b', 1), cite('c', 2)]).map((c) => c.id)).toEqual(['a', 'c'])
})

const edge = (source: string, target: string, label = 'addresses limitation') => ({ id: `${source}>${target}`, source, target, label })

test('notes and labels never cover each other, and the graph looks the same every time', () => {
  const ids = Array.from({ length: 30 }, (_, i) => `n${i}`)
  const edges = ids.slice(1).map((target, i) => edge(ids[i >> 1]!, target))
  const graph = layoutGraph(ids, edges)
  const boxes = [...graph.positions].map(([id, p]) => ({ ...p, ...(id.includes('>') ? { width: labelWidth('addresses limitation'), height: 22 } : NODE) }))
  const covered = boxes.flatMap((a, i) => boxes.slice(i + 1).filter((b) =>
    Math.abs(a.x - b.x) < (a.width + b.width) / 2 - 1 && Math.abs(a.y - b.y) < (a.height + b.height) / 2 - 1))
  expect(covered).toEqual([])
  expect(layoutGraph(ids, edges)).toEqual(graph)
})

test('removing a link leaves the other notes about where they were', () => {
  const ids = ['a', 'b', 'c', 'd', 'e', 'f']
  const edges = [edge('a', 'b'), edge('b', 'c'), edge('c', 'd'), edge('d', 'a'), edge('e', 'f')]
  const before = layoutGraph(ids, edges).positions
  const after = layoutGraph(ids, edges.slice(0, -1), before).positions
  // Compared relative to one note, since the whole picture may shift inside its frame.
  const from = (p: typeof before, id: string) => ({ x: p.get(id)!.x - p.get('a')!.x, y: p.get(id)!.y - p.get('a')!.y })
  for (const id of ['b', 'c', 'd']) {
    expect(Math.hypot(from(after, id).x - from(before, id).x, from(after, id).y - from(before, id).y)).toBeLessThan(60)
  }
})

test('an empty graph has no size', () => expect(layoutGraph([], [])).toEqual({ positions: new Map(), width: 0, height: 0 }))

test('a trace reads as one line and a line per step', () => {
  const trace = {
    seconds: 34.2, model_calls: 2, tokens_in: 9000, tokens_out: 345, waited: 12,
    steps: [{ name: 'understand', seconds: 0 }, { name: 'tool', seconds: 10.4 }, { name: 'write', seconds: 3.21 }],
    calls: [{ step: 'write', model: 'm', seconds: 3, waited: 0, tokens_in: 9000, tokens_out: 345, error: null }],
    searches: [{ step: 'tool', query: 'q', passages: 8, best: 0.993, seconds: 10 }],
  }
  expect(traceSummary(trace)).toBe('Took 34 s: 2 model calls, 9,345 tokens, 12 s waiting for the model')
  expect(traceSteps(trace)).toEqual(['Searching: 10 s (search, best match 0.99)', 'Writing the answer: 3.2 s (m, 9,345 tokens)'])
})

test('a new layout is shifted to where the notes were', () => {
  const before = new Map([['a', { x: 0, y: 0 }], ['b', { x: 100, y: 0 }], ['gone', { x: 900, y: 900 }]])
  const after = new Map([['a', { x: 500, y: 40 }], ['b', { x: 620, y: 40 }], ['new', { x: 560, y: 140 }]])
  expect(inPlace(after, before)).toEqual(new Map([['a', { x: -10, y: 0 }], ['b', { x: 110, y: 0 }], ['new', { x: 50, y: 100 }]]))
  expect(inPlace(after)).toBe(after)
})

test('the arrow of a link ends at the edge of the note it points at', () => {
  const [a, label, b] = [{ x: 0, y: 0 }, { x: 300, y: 0 }, { x: 600, y: 0 }]
  const { path, tip } = linkCurve(a, label, b, true)
  const end = Number(path.split(' ').at(-2))
  expect(end).toBeGreaterThan(600 - NODE.width / 2 - 8)
  expect(end).toBeLessThanOrEqual(600 - NODE.width / 2 - 2)
  expect(tip).toContain(`M${end}`)
  expect(linkCurve(a, label, b, false)).toEqual({ path: 'M0 0Q300 0 600 0', tip: '' })
})

test('a spring comes to rest exactly where it belongs', () => {
  const body = { x: 0, y: 0, vx: 0, vy: 0 }
  let steps = 0
  while (!springStep(body, { x: 200, y: -50 }, 1 / 60) && steps < 500) steps++
  expect(steps).toBeLessThan(90) // a second and a half
  expect(body).toEqual({ x: 200, y: -50, vx: 0, vy: 0 })
})

test('chats are grouped by day, and empty groups are left out', () => {
  const now = new Date(2026, 5, 15, 9)
  const chat = (day: number, hour = 12) => ({ updated_at: new Date(2026, 5, day, hour).toISOString() })
  const groups = byAge([chat(15, 8), chat(15, 0), chat(14, 23), chat(9), chat(1)], now)
  expect(groups.map((g) => [g.label, g.items.length])).toEqual([['Today', 2], ['Yesterday', 1], ['Last 7 days', 1], ['Older', 1]])
  expect(byAge([chat(1)], now).map((g) => g.label)).toEqual(['Older'])
})

test('a search finds all typed words in any order', () => {
  expect(matches('Dense Passage Retrieval', 'retr dense')).toBe(true)
  expect(matches('Dense Passage Retrieval', 'dense bert')).toBe(false)
  expect(matches('Dense Passage Retrieval', ' ')).toBe(true)
})

test('the composer says how many questions are left, and when more come', () => {
  const budget = (left: number | null) => ({ limit: left === null ? null : 5, asked: 0, left, resets_at: '2026-12-28T00:00:00+00:00' })
  expect(budgetLine(budget(null))).toBeNull()
  expect(budgetLine(undefined)).toBeNull()
  expect(budgetLine(budget(3))).toBe('3 questions left today')
  expect(budgetLine(budget(1))).toBe('1 question left today')
  expect(budgetLine(budget(0), (iso) => `[${iso}]`)).toBe('No questions left today. You can ask again at [2026-12-28T00:00:00+00:00].')
  expect([outOfQuestions(budget(0)), outOfQuestions(budget(2)), outOfQuestions(budget(null))]).toEqual([true, false, false])
})

test('durations and shares read naturally', () => {
  expect([duration(null), duration(0.84), duration(34.4), duration(125), duration(120)]).toEqual(['–', '0.8 s', '34 s', '2 min 5 s', '2 min'])
  expect([percent(1, 4), percent(0, 0)]).toEqual(['25%', '–'])
})
