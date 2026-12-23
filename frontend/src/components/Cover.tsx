import { useState } from 'react'
import type { PaperRef } from '../lib/api'

/**
 * The first page of a paper. Until the picture is there, and for a file that can't be drawn, a page
 * with grey lines stands in.
 */
export function Cover({ paper, scanning }: { paper: PaperRef; scanning?: boolean }) {
  const [state, setState] = useState<'loading' | 'shown' | 'missing'>('loading')
  return (
    <span className={`cover ${state} ${scanning ? 'scanning' : ''}`} aria-hidden>
      {state !== 'missing' && (
        <img src={`/api/papers/${paper.id}/cover`} alt="" loading="lazy" decoding="async" draggable={false}
          onLoad={() => setState('shown')} onError={() => setState('missing')} />
      )}
    </span>
  )
}

/** The papers behind something, as a small overlapping row. */
export function CoverRow({ papers, max = 4 }: { papers: PaperRef[]; max?: number }) {
  const distinct = [...new Map(papers.map((p) => [p.id, p])).values()]
  if (!distinct.length) return null
  return (
    <span className="cover-row" aria-hidden>
      {distinct.slice(0, max).map((p) => <Cover key={p.id} paper={p} />)}
      {distinct.length > max && <span className="cover-more">+{distinct.length - max}</span>}
    </span>
  )
}
