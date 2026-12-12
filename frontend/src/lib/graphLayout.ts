import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from 'd3-force'

export const NODE = { width: 168, height: 48 }
const MARGIN = 24

export interface Point { x: number; y: number }
interface SimNode extends SimulationNodeDatum { id: string }

/**
 * Positions for the notes, with the links' ends pulled together.
 *
 * Runs to completion up front, so the picture stands still and is the same on every visit.
 */
export function layoutGraph(ids: string[], links: { source: string; target: string }[]) {
  const nodes: SimNode[] = ids.map((id) => ({ id }))
  forceSimulation(nodes)
    .force('link', forceLink<SimNode, { source: string; target: string }>(links.map((l) => ({ ...l }))).id((n) => n.id).distance(210).strength(0.6))
    .force('repel', forceManyBody().strength(-320))
    .force('collide', forceCollide(NODE.width / 2 + 14).strength(1))
    .force('x', forceX().strength(0.05))
    .force('y', forceY().strength(0.12)) // a wide picture suits most screens
    .stop()
    .tick(300)

  const left = Math.min(...nodes.map((n) => n.x!)) - NODE.width / 2 - MARGIN
  const top = Math.min(...nodes.map((n) => n.y!)) - NODE.height / 2 - MARGIN
  const positions = new Map<string, Point>(nodes.map((n) => [n.id, { x: n.x! - left, y: n.y! - top }]))
  const all = [...positions.values()]
  return {
    positions,
    width: Math.max(0, ...all.map((p) => p.x)) + NODE.width / 2 + MARGIN,
    height: Math.max(0, ...all.map((p) => p.y)) + NODE.height / 2 + MARGIN,
  }
}
