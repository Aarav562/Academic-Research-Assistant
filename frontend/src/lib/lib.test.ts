import type { Citation } from './api'
import { citeMarkers } from './citeMarkers'
import { labelWidth, layoutGraph, NODE } from './graphLayout'
import { describeStep, progress, traceSteps, traceSummary } from './steps'
import { mergeCitations } from './workspace'

const text = (value: string) => ({ type: 'text', value })

test('only markers that have a citation become links', () => {
  const tree = { type: 'root', children: [{ type: 'paragraph', children: [text('Low rank [1], see [12].')] }] }
  citeMarkers({ markers: new Set(['1']) })(tree)
  expect(tree.children[0]!.children).toEqual([
    text('Low rank '), { type: 'link', url: '#cite-1', children: [text('1')] }, text(', see '), text('[12]'), text('.'),
  ])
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
  expect(progress(['Classified task as `direct_llm`', '✓ Generated grounded answer'], 2)).toBe('Writing the answer')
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
  const boxes = [...graph.positions].map(([id, p]) => ({ ...p, ...(id.includes('>') ? { width: labelWidth('addresses limitation'), height: 18 } : NODE) }))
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
