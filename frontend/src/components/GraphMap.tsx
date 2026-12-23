import { Maximize, Minus, NotebookPen, Plus, WandSparkles } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import { LINK_KINDS, plural, type Link, type LinkKind, type Note } from '../lib/api'
import { inPlace, layoutGraph, linkCurve, NODE, type Point } from '../lib/graphLayout'
import { DIRECTED, KIND_LABELS } from '../lib/linkKinds'
import { useSprings } from '../lib/useSprings'
import { noteName } from '../pages/NotesPage'
import { Cover } from './Cover'
import { IconButton } from './ui'

export interface ViewProps {
  notes: Note[]
  links: Link[]
  selectedLink?: Link
  selectedNotes: Note[]
  onNote: (id: string, add: boolean) => void
  onLink: (id: string) => void
}

const ZOOM = { min: 0.25, max: 2.2, readable: 0.55, fit: 1.1 }
const DOTS = 24 // distance between the dots of the background
const DRAG_FROM = 4 // pixels a pointer has to move before a click becomes a drag

interface View { x: number; y: number; k: number }

const zoomed = (view: View, factor: number, at: Point): View => {
  const k = Math.min(ZOOM.max, Math.max(ZOOM.min, view.k * factor))
  return { k, x: at.x - ((at.x - view.x) * k) / view.k, y: at.y - ((at.y - view.y) * k) / view.k }
}

/**
 * The notes as cards that can be moved, on a ground that can be moved and zoomed.
 *
 * layoutGraph() decides where things belong. Springs bring them there, so a change of the graph is
 * something you can follow, and a card that is dragged takes its neighbours along a little.
 */
export function GraphMap({ notes, links, selectedLink, selectedNotes, onNote, onLink, onClear, connecting }: ViewProps & { onClear: () => void; connecting: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 })
  const [gliding, setGliding] = useState(false) // the view moves by itself, not under a finger
  const [pointed, setPointed] = useState<{ note?: string; link?: string }>({})
  const [hidden, setHidden] = useState<ReadonlySet<LinkKind>>(new Set())
  const [tidied, setTidied] = useState(0)
  const moved = useRef(false) // by the user, so a change of the graph leaves the view alone

  // Only a change of the graph's shape moves things; editing a note or a link's reason doesn't.
  // What moves starts from where it was, so deleting one link doesn't rearrange the rest. While links
  // are being added the notes stay put as well. After that, a new layout untangles them all at once.
  const shape = JSON.stringify([
    notes.map((n) => n.id).sort(),
    links.map((l) => [l.id, l.source_id, l.target_id, KIND_LABELS[l.kind]]).sort((a, b) => a[0]!.localeCompare(b[0]!)),
  ])
  const [laid, setLaid] = useState({ shape: '', settled: '', connecting, tidied, homes: new Map<string, Point>() })
  if (laid.shape !== shape || laid.connecting !== connecting || laid.tidied !== tidied) {
    const untangle = !connecting && (laid.tidied !== tidied || (laid.connecting && laid.settled !== shape))
    let homes = laid.homes
    if (untangle || laid.shape !== shape) {
      const [ids, edges] = JSON.parse(shape) as [string[], [string, string, string, string][]]
      const layout = layoutGraph(ids, edges.map(([id, source, target, label]) => ({ id, source, target, label })), untangle ? undefined : homes)
      homes = inPlace(layout.positions, homes)
    }
    setLaid({ shape, settled: connecting ? laid.settled : shape, connecting, tidied, homes })
  }
  const { homes } = laid

  const drag = useRef<{ id: string; to: Point }>(undefined)
  const byId = new Map(links.map((l) => [l.id, l]))
  const { now, wake } = useSprings(homes, (id, home, now) => {
    const link = byId.get(id)
    if (link) { // a label stays between its two notes
      const shift = (axis: 'x' | 'y') => [link.source_id, link.target_id].reduce((sum, end) => sum + now(end)[axis] - homes.get(end)![axis], 0) / 2
      return { x: home.x + shift('x'), y: home.y + shift('y') }
    }
    const held = drag.current
    if (!held) return home
    if (held.id === id) return held.to
    if (!links.some((l) => (l.source_id === id && l.target_id === held.id) || (l.target_id === id && l.source_id === held.id))) return home
    const from = homes.get(held.id)!
    return { x: home.x + (held.to.x - from.x) * 0.28, y: home.y + (held.to.y - from.y) * 0.28 }
  })

  const glide = (next: View | ((v: View) => View)) => {
    setGliding(true)
    setView(next)
  }
  const fitted = (): View => {
    const { clientWidth: width, clientHeight: height } = box.current!
    const points = notes.flatMap((n) => homes.get(n.id) ?? [])
    if (!points.length || !width) return { x: 0, y: 0, k: 1 }
    const [left, right] = [Math.min(...points.map((p) => p.x)) - NODE.width / 2, Math.max(...points.map((p) => p.x)) + NODE.width / 2]
    const [top, bottom] = [Math.min(...points.map((p) => p.y)) - NODE.height / 2, Math.max(...points.map((p) => p.y)) + NODE.height / 2]
    const room = { left: 28, right: 72, top: 24, bottom: 72 } // the buttons are on the right, the legend at the bottom
    const [across, down] = [width - room.left - room.right, height - room.top - room.bottom]
    const k = Math.min(ZOOM.fit, Math.max(ZOOM.readable, Math.min(across / (right - left), down / (bottom - top))))
    return { k, x: room.left + across / 2 - (k * (left + right)) / 2, y: room.top + down / 2 - (k * (top + bottom)) / 2 }
  }
  const fit = useRef(fitted)
  fit.current = fitted

  // Show all of it: at first, when the graph has changed, and when there is more or less room.
  const placed = useRef(false)
  useLayoutEffect(() => {
    if (!homes.size) return
    if (!placed.current) setView(fit.current())
    else if (!moved.current) glide(fit.current())
    placed.current = true
  }, [homes])
  useLayoutEffect(() => { // a layout effect, so that it has stopped watching before the map is taken off the page
    const observer = new ResizeObserver(() => { if (!moved.current) setView(fit.current()) })
    observer.observe(box.current!)
    return () => observer.disconnect()
  }, [])

  // React listens to the wheel passively, which can't stop the page from zooming along.
  useEffect(() => {
    const element = box.current!
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const { left, top } = element.getBoundingClientRect()
      moved.current = true
      setGliding(false)
      const lines = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 32 : 1
      setView((v) => zoomed(v, Math.exp(-e.deltaY * lines * (e.ctrlKey ? 0.01 : 0.0016)), { x: e.clientX - left, y: e.clientY - top }))
    }
    element.addEventListener('wheel', onWheel, { passive: false })
    return () => element.removeEventListener('wheel', onWheel)
  }, [])

  // One pointer moves the ground or a card. Two fingers zoom.
  const pointers = useRef(new Map<number, Point>())
  const press = useRef<{ id: number; note?: string; from: Point; start: Point; dragging: boolean }>(undefined)
  const wasDrag = useRef(false)

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0 || (e.target as Element).closest('.map-tools, .legend')) return
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    wasDrag.current = false
    const note = (e.target as Element).closest<HTMLElement>('.node')?.dataset.note
    const start = note ? { ...now(note) } : { x: view.x, y: view.y }
    press.current = { id: e.pointerId, note, from: { x: e.clientX, y: e.clientY }, start, dragging: false }
  }
  const onPointerMove = (e: React.PointerEvent) => {
    const before = pointers.current.get(e.pointerId)
    if (!before) return
    if (!e.buttons) return onPointerUp(e) // it was let go outside the window
    const here = { x: e.clientX, y: e.clientY }
    const other = [...pointers.current].find(([id]) => id !== e.pointerId)?.[1]
    pointers.current.set(e.pointerId, here)
    if (other) {
      const { left, top } = box.current!.getBoundingClientRect()
      const factor = Math.hypot(here.x - other.x, here.y - other.y) / Math.max(1, Math.hypot(before.x - other.x, before.y - other.y))
      moved.current = wasDrag.current = true
      setGliding(false)
      setView((v) => {
        const z = zoomed(v, factor, { x: (here.x + other.x) / 2 - left, y: (here.y + other.y) / 2 - top })
        return { ...z, x: z.x + (here.x - before.x) / 2, y: z.y + (here.y - before.y) / 2 }
      })
      return
    }
    const p = press.current
    if (!p || p.id !== e.pointerId) return
    const [dx, dy] = [here.x - p.from.x, here.y - p.from.y]
    if (!p.dragging) {
      if (Math.hypot(dx, dy) < DRAG_FROM) return
      p.dragging = wasDrag.current = true
      box.current!.setPointerCapture(e.pointerId)
      setGliding(false)
      setPointed({})
    }
    if (p.note) {
      drag.current = { id: p.note, to: { x: p.start.x + dx / view.k, y: p.start.y + dy / view.k } }
      wake()
    } else {
      moved.current = true
      setView((v) => ({ ...v, x: p.start.x + dx, y: p.start.y + dy }))
    }
  }
  const onPointerUp = (e: React.PointerEvent) => {
    pointers.current.delete(e.pointerId)
    press.current = undefined
    const held = drag.current
    if (!held) return
    drag.current = undefined
    moved.current = true
    // The card belongs where it was let go. Its neighbours go back.
    const next = new Map(homes).set(held.id, held.to)
    for (const l of links.filter((l) => l.source_id === held.id || l.target_id === held.id)) {
      const [from, label] = [homes.get(held.id)!, homes.get(l.id)!]
      next.set(l.id, { x: label.x + (held.to.x - from.x) / 2, y: label.y + (held.to.y - from.y) / 2 })
    }
    setLaid((l) => ({ ...l, homes: next }))
  }

  /** Brings a card that is reached with the keyboard into view. */
  const reveal = (e: React.FocusEvent<HTMLElement>, id: string) => {
    const element = box.current!
    if (!e.currentTarget.matches(':focus-visible')) return
    const p = homes.get(id)!
    const [x, y] = [view.x + p.x * view.k, view.y + p.y * view.k]
    if (x > 80 && x < element.clientWidth - 80 && y > 40 && y < element.clientHeight - 90) return
    glide((v) => ({ ...v, x: element.clientWidth / 2 - p.x * v.k, y: element.clientHeight / 2 - p.y * v.k }))
  }
  const zoomBy = (factor: number) => {
    moved.current = true
    glide((v) => zoomed(v, factor, { x: box.current!.clientWidth / 2, y: box.current!.clientHeight / 2 }))
  }
  const fitAgain = () => {
    moved.current = false
    glide(fit.current())
  }

  const shown = links.filter((l) => !hidden.has(l.kind) && homes.has(l.id))
  // What is pointed at goes before what is selected: it answers the question of the moment.
  const pointedLink = shown.find((l) => l.id === pointed.link)
  const focusLink = pointedLink ?? (pointed.note ? undefined : selectedLink)
  const chosen = new Set(focusLink ? [focusLink.source_id, focusLink.target_id] : pointed.note ? [pointed.note] : selectedNotes.map((n) => n.id))
  const touches = (l: Link) => l === focusLink || (!focusLink && (chosen.has(l.source_id) || chosen.has(l.target_id)))
  const near = new Set([...chosen, ...shown.filter(touches).flatMap((l) => [l.source_id, l.target_id])])
  const dim = (on: boolean) => (chosen.size && !on ? 'dim' : '')
  const isSelected = (n: Note) => selectedNotes.includes(n) || selectedLink?.source_id === n.id || selectedLink?.target_id === n.id
  const kinds = (Object.keys(KIND_LABELS) as LinkKind[]).filter((kind) => links.some((l) => l.kind === kind))
  const names = new Map(notes.map((n) => [n.id, noteName(n)]))

  return (
    <div className={`map ${connecting ? 'connecting' : ''}`} ref={box} role="group" aria-label={`${plural(notes.length, 'note')}, ${plural(links.length, 'link')}`}
      style={{ backgroundSize: `${DOTS * view.k}px ${DOTS * view.k}px`, backgroundPosition: `${view.x}px ${view.y}px` }}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
      onClickCapture={(e) => { if (wasDrag.current) { e.stopPropagation(); wasDrag.current = false } }}
      onClick={(e) => { if (e.target === e.currentTarget || (e.target as Element).classList.contains('world')) onClear() }}
      onKeyDown={(e) => e.key === 'Escape' && onClear()}>
      <div className={`world ${gliding ? 'gliding' : ''}`} style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})` }}>
        <svg className="edges" aria-hidden>
          {shown.map((l) => {
            const { path, tip } = linkCurve(now(l.source_id), now(l.id), now(l.target_id), DIRECTED.has(l.kind))
            const strong = l === focusLink || l === selectedLink
            return (
              <g key={l.id} data-kind={l.kind} className={`edge ${strong ? 'strong' : ''} ${dim(touches(l))}`} onClick={() => onLink(l.id)}
                onPointerEnter={() => setPointed({ link: l.id })} onPointerLeave={() => setPointed({})}>
                <path className="hit" d={path} />
                <path className="line" d={path} pathLength={1} />
                {strong && <path className="flow" d={path} />}
                {tip && <path className="tip" d={tip} />}
              </g>
            )
          })}
        </svg>
        {shown.map((l) => {
          const p = now(l.id)
          return (
            <button key={l.id} type="button" data-kind={l.kind} className={`edge-label ${dim(touches(l))}`} aria-pressed={l === selectedLink}
              aria-label={`${names.get(l.source_id)} ${LINK_KINDS[l.kind]} ${names.get(l.target_id)}`}
              style={{ transform: `translate(${p.x}px, ${p.y}px) translate(-50%, -50%)` }} onClick={() => onLink(l.id)} onFocus={(e) => reveal(e, l.id)}
              onPointerEnter={() => setPointed({ link: l.id })} onPointerLeave={() => setPointed({})}>
              <span>{KIND_LABELS[l.kind]}</span>
            </button>
          )
        })}
        {notes.map((n, i) => {
          if (!homes.has(n.id)) return null
          const p = now(n.id)
          const paper = n.citations[0]?.paper
          return (
            <button key={n.id} type="button" data-note={n.id} className={`node ${dim(near.has(n.id))}`} aria-pressed={isSelected(n)} aria-label={names.get(n.id)}
              style={{ width: NODE.width, height: NODE.height, transform: `translate(${p.x - NODE.width / 2}px, ${p.y - NODE.height / 2}px)`, '--i': i % 12 } as CSSProperties}
              onClick={(e) => onNote(n.id, e.shiftKey || e.ctrlKey || e.metaKey)} onFocus={(e) => reveal(e, n.id)}
              onPointerEnter={(e) => e.pointerType === 'mouse' && !e.buttons && setPointed({ note: n.id })} onPointerLeave={() => setPointed({})}>
              <span className="node-card">
                {paper ? <Cover paper={paper} /> : <span className="node-icon"><NotebookPen size={16} aria-hidden /></span>}
                <span className="node-name">{names.get(n.id)}</span>
              </span>
            </button>
          )
        })}
      </div>

      {kinds.length > 0 && (
        <div className="legend" role="group" aria-label="Kinds of links to show">
          {kinds.map((kind) => (
            <button key={kind} type="button" data-kind={kind} aria-pressed={!hidden.has(kind)} title={hidden.has(kind) ? 'Show these links' : 'Hide these links'}
              onClick={() => setHidden((h) => { const next = new Set(h); if (!next.delete(kind)) next.add(kind); return next })}>
              <i aria-hidden />{KIND_LABELS[kind]} <span className="count">{links.filter((l) => l.kind === kind).length}</span>
            </button>
          ))}
        </div>
      )}
      <div className="map-tools">
        <IconButton label="Zoom in" onClick={() => zoomBy(1.3)}><Plus size={17} /></IconButton>
        <IconButton label="Zoom out" onClick={() => zoomBy(1 / 1.3)}><Minus size={17} /></IconButton>
        <IconButton label="Show everything" onClick={fitAgain}><Maximize size={16} /></IconButton>
        <IconButton label="Tidy up" onClick={() => { moved.current = false; setTidied((n) => n + 1) }}><WandSparkles size={16} /></IconButton>
      </div>
    </div>
  )
}
