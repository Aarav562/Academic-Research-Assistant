import { expect, test } from 'vitest'
import type { Citation } from './api'
import { citeMarkers } from './citeMarkers'
import { layoutGraph, NODE } from './graphLayout'
import { describeStep, progress } from './steps'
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
})

test('the waiting line follows the last finished step', () => {
  expect(progress([], 2)).toBe('Reading the question')
  expect(progress(['Classified task as `search_research_papers`'], 2)).toBe('Searching 2 papers')
  expect(progress(['Classified task as `search_research_papers`', 'Retrieved 6 relevant passages'], 2)).toBe('Writing the answer')
})

test('the same passage is attached to a note once', () => {
  const cite = (id: string, page: number) => ({ id, page, excerpt: 'x', paper: { id: 'p' } }) as Citation
  expect(mergeCitations([cite('a', 1)], [cite('b', 1), cite('c', 2)]).map((c) => c.id)).toEqual(['a', 'c'])
})

test('notes never overlap in the graph, and it looks the same every time', () => {
  const ids = Array.from({ length: 30 }, (_, i) => `n${i}`)
  const links = ids.slice(1).map((target, i) => ({ source: ids[i >> 1]!, target }))
  const graph = layoutGraph(ids, links)
  const points = [...graph.positions.values()]
  points.forEach((a, i) => points.slice(i + 1).forEach((b) =>
    expect(Math.abs(a.x - b.x) >= NODE.width || Math.abs(a.y - b.y) >= NODE.height).toBe(true)))
  expect(layoutGraph(ids, links)).toEqual(graph)
})
