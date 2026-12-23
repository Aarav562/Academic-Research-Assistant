import { useCallback, useEffect, useReducer, useRef } from 'react'
import type { Point } from './graphLayout'

const STIFFNESS = 190
const DAMPING = 21 // a little under critical, so things overshoot slightly before they settle

interface Body extends Point { vx: number; vy: number }

const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches

/** Moves one body towards its target for `dt` seconds. Returns whether it has arrived. */
export function springStep(body: Body, target: Point, dt: number) {
  body.vx += ((target.x - body.x) * STIFFNESS - body.vx * DAMPING) * dt
  body.vy += ((target.y - body.y) * STIFFNESS - body.vy * DAMPING) * dt
  body.x += body.vx * dt
  body.y += body.vy * dt
  const settled = Math.hypot(body.vx, body.vy) < 2 && Math.hypot(target.x - body.x, target.y - body.y) < 0.2
  if (settled) Object.assign(body, target, { vx: 0, vy: 0 })
  return settled
}

/**
 * Points that glide to where they belong when that changes. `targetOf` is asked on every frame, so a
 * target may depend on where other points are. What is new appears in its place.
 */
export function useSprings(homes: Map<string, Point>, targetOf: (id: string, home: Point, now: (id: string) => Point) => Point) {
  const bodies = useRef(new Map<string, Body>())
  const [, redraw] = useReducer((n: number) => n + 1, 0)
  const frame = useRef(0)
  const latest = useRef({ homes, targetOf })
  latest.current = { homes, targetOf }

  for (const id of bodies.current.keys()) if (!homes.has(id)) bodies.current.delete(id)
  for (const [id, home] of homes) if (!bodies.current.has(id)) bodies.current.set(id, { ...home, vx: 0, vy: 0 })

  const now = useCallback((id: string): Point => bodies.current.get(id)!, [])

  /** Call this when a target has changed for a reason other than new homes. */
  const wake = useCallback(() => {
    if (frame.current) return
    let last = performance.now()
    const tick = (time: number) => {
      const dt = Math.min(0.03, Math.max(0.001, (time - last) / 1000))
      last = time
      const { homes, targetOf } = latest.current
      let moving = false
      for (const [id, body] of bodies.current) {
        const target = targetOf(id, homes.get(id) ?? body, now)
        if (still()) Object.assign(body, target, { vx: 0, vy: 0 })
        else if (!springStep(body, target, dt)) moving = true
      }
      frame.current = moving ? requestAnimationFrame(tick) : 0
      redraw()
    }
    frame.current = requestAnimationFrame(tick)
  }, [now])

  useEffect(wake, [homes, wake])
  useEffect(() => () => {
    cancelAnimationFrame(frame.current)
    frame.current = 0
  }, [])

  return { now, wake }
}
