import { ChevronDown, Library } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { paperName, plural, type Paper } from '../lib/api'
import { isIndexing } from '../lib/queries'
import { Cover } from './Cover'

export interface Selection {
  all_papers: boolean
  paper_ids: string[]
}

/** The papers a question can use. Failed papers are left out: there is nothing to search in them. */
export const inScope = (papers: Paper[], s: Selection) =>
  papers.filter((p) => p.status !== 'failed' && (s.all_papers || s.paper_ids.includes(p.id)))

export function PaperPicker({ papers, selection, onChange }: { papers: Paper[]; selection: Selection; onChange: (s: Selection) => void }) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const usable = papers.filter((p) => p.status !== 'failed')
  const chosen = inScope(papers, selection)

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: PointerEvent) => !root.current?.contains(e.target as Node) && setOpen(false)
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  const toggle = (id: string) => {
    const ids = chosen.map((p) => p.id)
    onChange({ all_papers: false, paper_ids: ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id] })
  }
  const label = selection.all_papers ? 'All papers' : chosen.length === 1 ? paperName(chosen[0]!) : chosen.length ? plural(chosen.length, 'paper') : 'No papers'

  return (
    <div className="picker" ref={root} onKeyDown={(e) => {
      if (e.key === 'Escape' && open) {
        e.stopPropagation()
        setOpen(false)
        root.current?.querySelector('button')?.focus()
      }
    }}>
      <button type="button" className="button quiet picker-button" aria-expanded={open} aria-label={`Papers to search: ${label}`} onClick={() => setOpen(!open)}>
        <Library size={16} aria-hidden /> <span className="truncate">{label}</span>
        <ChevronDown size={15} />
      </button>
      {open && (
        <div className="popover" role="group" aria-label="Papers to search">
          <label className="check">
            <input type="checkbox" checked={selection.all_papers} autoFocus
              onChange={(e) => onChange({ all_papers: e.target.checked, paper_ids: e.target.checked ? [] : usable.map((p) => p.id) })} />
            <span>All papers, including new ones</span>
          </label>
          <hr />
          {usable.map((p) => (
            <label key={p.id} className="check">
              <input type="checkbox" checked={chosen.includes(p)} onChange={() => toggle(p.id)} />
              <Cover paper={p} />
              <span>{paperName(p)}{isIndexing(p) && <span className="detail"> (indexing)</span>}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  )
}
