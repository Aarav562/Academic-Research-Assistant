import { useState, type CSSProperties } from 'react'
import { paperName, plural, type Paper } from '../lib/api'
import { isIndexing } from '../lib/queries'
import { Cover } from './Cover'
import { inScope, type Selection } from './PaperPicker'
import { useIsMobile } from './ui'

/** The newest papers, held like a hand of cards. Picking some limits the question to them. */
export function PaperFan({ papers, selection, onChange }: { papers: Paper[]; selection: Selection; onChange: (s: Selection) => void }) {
  const held = papers.filter((p) => p.status !== 'failed').slice(0, useIsMobile() ? 5 : 7)
  const [pointed, setPointed] = useState<Paper>()
  const picked = selection.all_papers ? [] : inScope(papers, selection)
  const rest = papers.filter((p) => p.status !== 'failed').length - held.length

  const pick = (paper: Paper) => {
    const ids = picked.map((p) => p.id)
    const next = ids.includes(paper.id) ? ids.filter((id) => id !== paper.id) : [...ids, paper.id]
    onChange(next.length ? { all_papers: false, paper_ids: next } : { all_papers: true, paper_ids: [] })
  }
  return (
    <div className={`fan ${picked.length ? 'picking' : ''}`} role="group" aria-label="Ask only about some papers">
      <div className="fan-cards">
        {held.map((p, i) => (
          <button key={p.id} type="button" className="fan-card" aria-pressed={picked.includes(p)} aria-label={paperName(p)}
            style={{ '--at': i - (held.length - 1) / 2, '--i': i } as CSSProperties} onClick={() => { pick(p); setPointed(undefined) }}
            onPointerEnter={() => setPointed(p)} onPointerLeave={() => setPointed(undefined)} onFocus={() => setPointed(p)} onBlur={() => setPointed(undefined)}>
            <Cover paper={p} scanning={isIndexing(p)} />
          </button>
        ))}
      </div>
      <p className="fan-caption">
        {pointed ? <span className="paper-words">{paperName(pointed)}</span>
          : picked.length ? `Asking only ${picked.length === 1 ? 'this paper' : `these ${picked.length} papers`}`
          : rest > 0 ? `Asking all ${papers.filter((p) => p.status !== 'failed').length} papers. The newest are shown.`
          : held.length === 1 ? 'Asking this paper' : `Asking all ${plural(held.length, 'paper')}. Pick some to narrow it down.`}
      </p>
    </div>
  )
}
