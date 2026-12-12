import { NotebookPen } from 'lucide-react'
import { memo } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { paperName, type Citation } from '../lib/api'
import { citeMarkers } from '../lib/citeMarkers'
import { useWorkspace } from '../lib/workspace'
import { IconButton } from './ui'

export function CitationChip({ citation }: { citation: Citation }) {
  const { openPdf } = useWorkspace()
  const where = `${paperName(citation.paper)}, page ${citation.page}`
  return (
    <button type="button" className="cite" title={where} aria-label={`Source ${citation.marker}: ${where}`}
      onClick={() => openPdf({ paper: citation.paper, page: citation.page, citation })}>
      {citation.marker}
    </button>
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

/** The passages behind an answer or a note. */
export function Sources({ citations, onAdd, onRemove }: {
  citations: Citation[]
  onAdd?: (citation: Citation) => void
  onRemove?: (citation: Citation) => void
}) {
  const { openPdf, pdf } = useWorkspace()
  return (
    <ol className="sources">
      {citations.map((c) => (
        <li key={c.id} className={pdf?.citation?.id === c.id ? 'open' : undefined}>
          <span className="cite-number" aria-hidden>{c.marker}</span>
          <button type="button" className="source" onClick={() => openPdf({ paper: c.paper, page: c.page, citation: c })}>
            <span className="source-head">
              <span className="source-title truncate">{paperName(c.paper)}</span>
              <span className="source-page">p. {c.page}</span>
            </span>
            <span className="source-excerpt">{c.excerpt}</span>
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
