import { forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from 'd3-force'

export const NODE = { width: 196, height: 60 }
const LABEL_HEIGHT = 22
const MARGIN = 24
const GAP = 14 // free space kept around every box

export const labelWidth = (text: string) => text.length * 6.4 + 26

export interface Point { x: number; y: number }
interface Edge { id: string; source: string; target: string; label: string }
interface Box extends SimulationNodeDatum { id: string; width: number; height: number }

/** Pushes overlapping boxes apart, along the shorter way out. */
function separate() {
  let boxes: Box[] = []
  const force = () => {
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i]!
        const b = boxes[j]!
        const overlapX = (a.width + b.width) / 2 + GAP - Math.abs(a.x! - b.x!)
        const overlapY = (a.height + b.height) / 2 + GAP - Math.abs(a.y! - b.y!)
        if (overlapX <= 0 || overlapY <= 0) continue
        const axis = overlapX < overlapY ? 'x' : 'y'
        const push = (Math.min(overlapX, overlapY) / 2) * (a[axis]! <= b[axis]! ? -1 : 1)
        a[axis]! += push
        b[axis]! -= push
      }
    }
  }
  force.initialize = (nodes: Box[]) => { boxes = nodes }
  return force
}

/**
 * Positions for the notes and for the label of each link, by their IDs. A label is a box of its own
 * between the two notes, so that it never ends up behind one.
 *
 * Runs to completion up front, so the picture stands still and is the same on every visit. With
 * the previous positions, whatever was there before stays roughly where it was.
 */
export function layoutGraph(ids: string[], edges: Edge[], previous?: Map<string, Point>) {
  const notes: Box[] = ids.map((id) => ({ id, width: NODE.width, height: NODE.height, ...previous?.get(id) }))
  const known = !!previous && ids.some((id) => previous.has(id))
  const pull = (pairs: { source: string; target: string }[], distance: number) =>
    forceLink<Box, { source: string | Box; target: string | Box }>(pairs).id((n) => n.id).distance(distance).strength(0.7)

  // The notes alone first: they untangle better without the labels between them.
  if (!known) {
    forceSimulation(notes)
      .force('link', pull(edges.map(({ source, target }) => ({ source, target })), 170))
      .force('repel', forceManyBody<Box>().strength(-900))
      .force('x', forceX<Box>().strength(0.06))
      .force('y', forceY<Box>().strength(0.06))
      .stop()
      .tick(300)
  }
  const byId = new Map(notes.map((n) => [n.id, n]))
  const middle = (e: Edge) => {
    const [a, b] = [byId.get(e.source)!, byId.get(e.target)!]
    return { x: ((a.x ?? 0) + (b.x ?? 0)) / 2, y: ((a.y ?? 0) + (b.y ?? 0)) / 2 }
  }
  const boxes: Box[] = [
    ...notes,
    ...edges.map((e) => ({ id: e.id, width: labelWidth(e.label), height: LABEL_HEIGHT, ...(previous?.get(e.id) ?? middle(e)) })),
  ]
  const simulation = forceSimulation(boxes)
    .alpha(0.15)
    .force('link', pull(edges.flatMap((e) => [{ source: e.source, target: e.id }, { source: e.id, target: e.target }]), 85))
    .force('repel', forceManyBody<Box>().strength((n) => (n.height === LABEL_HEIGHT ? -60 : -500)))
    .force('x', forceX<Box>().strength(0.06))
    .force('y', forceY<Box>().strength(0.06))
    .force('separate', separate())
    .stop()
    .tick(120)
  // Once more without the other forces, which can press boxes back together.
  for (const name of ['link', 'repel', 'x', 'y']) simulation.force(name, null)
  simulation.tick(100)

  const left = Math.min(...boxes.map((n) => n.x! - n.width / 2)) - MARGIN
  const top = Math.min(...boxes.map((n) => n.y! - n.height / 2)) - MARGIN
  return {
    positions: new Map<string, Point>(boxes.map((n) => [n.id, { x: n.x! - left, y: n.y! - top }])),
    width: boxes.length ? Math.max(...boxes.map((n) => n.x! + n.width / 2)) - left + MARGIN : 0,
    height: boxes.length ? Math.max(...boxes.map((n) => n.y! + n.height / 2)) - top + MARGIN : 0,
  }
}

/** Shifts a new layout so that the notes that were there before move as little as possible. */
export function inPlace(positions: Map<string, Point>, previous?: Map<string, Point>) {
  const kept = [...positions].flatMap(([id, p]) => {
    const before = previous?.get(id)
    return before ? { x: before.x - p.x, y: before.y - p.y } : []
  })
  if (!kept.length) return positions
  const x = kept.reduce((sum, d) => sum + d.x, 0) / kept.length
  const y = kept.reduce((sum, d) => sum + d.y, 0) / kept.length
  return new Map([...positions].map(([id, p]) => [id, { x: p.x + x, y: p.y + y }]))
}

/**
 * The curve of a link, from note to note through its label. With an arrow, the curve ends at the edge
 * of the target's box, and `tip` is the arrowhead.
 */
export function linkCurve(a: Point, label: Point, b: Point, arrow: boolean) {
  const bend = { x: 2 * label.x - (a.x + b.x) / 2, y: 2 * label.y - (a.y + b.y) / 2 }
  const at = (t: number) => ({
    x: (1 - t) ** 2 * a.x + 2 * t * (1 - t) * bend.x + t ** 2 * b.x,
    y: (1 - t) ** 2 * a.y + 2 * t * (1 - t) * bend.y + t ** 2 * b.y,
  })
  if (!arrow) return { path: `M${a.x} ${a.y}Q${bend.x} ${bend.y} ${b.x} ${b.y}`, tip: '' }
  let [out, inside] = [0.5, 1]
  for (let i = 0; i < 12; i++) {
    const t = (out + inside) / 2
    const p = at(t)
    if (Math.abs(p.x - b.x) < NODE.width / 2 + 3 && Math.abs(p.y - b.y) < NODE.height / 2 + 3) inside = t
    else out = t
  }
  const end = at(out)
  const back = at(out - 0.02)
  const angle = Math.atan2(end.y - back.y, end.x - back.x)
  const corner = (side: number) => `${end.x - 10 * Math.cos(angle + side * 0.45)} ${end.y - 10 * Math.sin(angle + side * 0.45)}`
  // The curve is drawn up to the box: the first part of a curve that is cut at `out`.
  const first = { x: a.x + (bend.x - a.x) * out, y: a.y + (bend.y - a.y) * out }
  return { path: `M${a.x} ${a.y}Q${first.x} ${first.y} ${end.x} ${end.y}`, tip: `M${end.x} ${end.y}L${corner(1)}L${corner(-1)}Z` }
}
