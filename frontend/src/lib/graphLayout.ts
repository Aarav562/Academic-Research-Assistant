import { forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from 'd3-force'

export const NODE = { width: 168, height: 48 }
const LABEL_HEIGHT = 18
const MARGIN = 24
const GAP = 14 // free space kept around every box

export const labelWidth = (text: string) => text.length * 6.4 + 12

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
