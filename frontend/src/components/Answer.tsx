import { NotebookPen } from 'lucide-react'
import { createContext, memo, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { paperName, type Citation } from '../lib/api'
import { citeMarkers } from '../lib/citeMarkers'
import { useWorkspace } from '../lib/workspace'
import { Cover } from './Cover'
import { IconButton } from './ui'

/** The source that is pointed at, so that its number in the text and its passage below light up together. */
const Pointed = createContext<{ id?: string; point: (id?: string) => void }>({ point: () => undefined })

export function EvidenceScope({ children }: { children: ReactNode }) {
  const [id, point] = useState<string>()
  return <Pointed value={useMemo(() => ({ id, point }), [id])}>{children}</Pointed>
}

const PREVIEW = { width: 340, height: 190, delay: 150 }

/** A look at the cited passage without leaving the text. The list of sources says the same, so it is hidden from screen readers. */
function Preview({ citation, chip }: { citation: Citation; chip: DOMRect }) {
  const above = chip.top > PREVIEW.height + 12
  const left = Math.max(8, Math.min(chip.left + chip.width / 2 - PREVIEW.width / 2, innerWidth - PREVIEW.width - 8))
  return createPortal(
    <div className={`preview ${above ? 'above' : ''}`} aria-hidden
      style={{ width: PREVIEW.width, left, ...(above ? { bottom: innerHeight - chip.top + 8 } : { top: chip.bottom + 8 }) }}>
      <Cover paper={citation.paper} />
      <div>
        <p className="preview-title">{paperName(citation.paper)}</p>
        <p className="preview-excerpt"><mark>{citation.excerpt}</mark></p>
        <p className="detail">Page {citation.page}. Click to read it there.</p>
      </div>
    </div>,
    document.body,
  )
}

export function CitationChip({ citation }: { citation: Citation }) {
  const { openPdf } = useWorkspace()
  const { id, point } = useContext(Pointed)
  const [chip, setChip] = useState<DOMRect>()
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const where = `${paperName(citation.paper)}, page ${citation.page}`

  const show = (element: HTMLElement) => {
    point(citation.id)
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setChip(element.getBoundingClientRect()), PREVIEW.delay)
  }
  const hide = () => {
    point(undefined)
    clearTimeout(timer.current)
    setChip(undefined)
  }
  useEffect(() => () => clearTimeout(timer.current), [])
  useEffect(() => {
    if (!chip) return
    const onKeyDown = (e: KeyboardEvent) => e.key === 'Escape' && setChip(undefined)
    const onScroll = () => setChip(undefined)
    addEventListener('keydown', onKeyDown)
    addEventListener('scroll', onScroll, { capture: true, passive: true })
    return () => {
      removeEventListener('keydown', onKeyDown)
      removeEventListener('scroll', onScroll, { capture: true })
    }
  }, [chip])

  return (
    <>
      <button type="button" className={`cite ${id === citation.id ? 'pointed' : ''}`} aria-label={`Source ${citation.marker}: ${where}`}
        onPointerEnter={(e) => e.pointerType === 'mouse' && show(e.currentTarget)} onPointerLeave={hide}
        onFocus={(e) => e.currentTarget.matches(':focus-visible') && show(e.currentTarget)} onBlur={hide}
        onClick={() => { hide(); openPdf({ paper: citation.paper, page: citation.page, citation }) }}>
        {citation.marker}
      </button>
      {chip && <Preview citation={citation} chip={chip} />}
    </>
  )
}

/** Markdown from the model, with [1] markers turned into buttons that open the cited page. */
export const CitedText = memo(function CitedText({ text, citations }: { text: string; citations: Citation[] }) {
  const byMarker = new Map(citations.map((c) => [String(c.marker), c]))
  return (
    <div className="prose">
      <Markdown
        remarkPlugins={[remarkGfm, [citeMarkers, { markers: new Set(byMarker.keys()) }]]}
        disallowedElements={['img']} // a model must not be able to load remote images
        components={{
          a: ({ href, children }) => {
            const citation = href?.startsWith('#cite-') ? byMarker.get(href.slice(6)) : undefined
            return citation ? <CitationChip citation={citation} /> : <a href={href} target="_blank" rel="noreferrer">{children}</a>
          },
        }}
      >
        {text}
      </Markdown>
    </div>
  )
})

/** The answer while it is written. Its numbers become sources once the citations are checked. */
export function DraftText({ text, writing }: { text: string; writing: boolean }) {
  return (
    <div className={`reply draft ${writing ? 'writing' : ''}`} aria-busy>
      <div className="prose">
        <Markdown
          remarkPlugins={[remarkGfm, [citeMarkers, { all: true }]]}
          disallowedElements={['img']}
          components={{
            a: ({ href, children }) => href?.startsWith('#cite-')
              ? <span className="cite unchecked">{children}</span>
              : <a href={href} target="_blank" rel="noreferrer">{children}</a>,
          }}
        >
          {text}
        </Markdown>
      </div>
    </div>
  )
}

/** The passages behind an answer or a note. */
export function Sources({ citations, onAdd, onRemove }: {
  citations: Citation[]
  onAdd?: (citation: Citation) => void
  onRemove?: (citation: Citation) => void
}) {
  const { openPdf, pdf } = useWorkspace()
  const { id, point } = useContext(Pointed)
  return (
    <ol className="sources">
      {citations.map((c) => (
        <li key={c.id} className={pdf?.citation?.id === c.id ? 'open' : id === c.id ? 'pointed' : undefined}
          onPointerEnter={() => point(c.id)} onPointerLeave={() => point(undefined)}>
          <button type="button" className="source" onClick={() => openPdf({ paper: c.paper, page: c.page, citation: c })}>
            <span className="source-cover"><Cover paper={c.paper} /><span className="cite-number" aria-hidden>{c.marker}</span></span>
            <span className="source-text">
              <span className="source-head">
                <span className="source-title truncate">{paperName(c.paper)}</span>
                <span className="source-page">p. {c.page}</span>
              </span>
              <span className="source-excerpt">{c.excerpt}</span>
            </span>
          </button>
          {onAdd && (
            <IconButton label={`Add source ${c.marker} to a note`} onClick={() => onAdd(c)}>
              <NotebookPen size={16} />
            </IconButton>
          )}
          {onRemove && <button type="button" className="button quiet" onClick={() => onRemove(c)}>Remove</button>}
        </li>
      ))}
    </ol>
  )
}
