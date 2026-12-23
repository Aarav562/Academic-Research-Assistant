import { LayoutGrid, List, MessageSquarePlus, Trash2 } from 'lucide-react'
import { useState, type CSSProperties } from 'react'
import { useNavigate } from 'react-router'
import { Cover } from '../components/Cover'
import { AddPdf, DropVeil, useFileDrop } from '../components/FileDrop'
import { ConfirmButton, Notice } from '../components/ui'
import { errorText, paperName, plural, type Paper } from '../lib/api'
import { isIndexing, useActions, usePapers } from '../lib/queries'
import { matches } from '../lib/search'
import { useStored } from '../lib/stored'
import { useWorkspace } from '../lib/workspace'

const STATUS: Record<Paper['status'], string> = { queued: 'Waiting to index', processing: 'Indexing', ready: 'Ready', failed: 'Failed' }

const ORDERS = {
  added: { label: 'Newest first', compare: () => 0 }, // the server's order
  title: { label: 'By title', compare: (a: Paper, b: Paper) => paperName(a).localeCompare(paperName(b)) },
  year: { label: 'By year', compare: (a: Paper, b: Paper) => (b.year ?? 0) - (a.year ?? 0) },
}
type Order = keyof typeof ORDERS

const searchable = (p: Paper) => [p.title, p.filename, p.authors, p.year, p.doi, p.arxiv_id].filter(Boolean).join(' ')

export function PapersPage() {
  const { data: papers, isPending, error, refetch } = usePapers()
  const { uploads, upload, dismissUpload } = useWorkspace()
  const [search, setSearch] = useState('')
  const [storedOrder, setOrder] = useStored('ara.papers.order', 'added')
  const [view, setView] = useStored('ara.papers.view', 'covers')
  const order: Order = storedOrder in ORDERS ? (storedOrder as Order) : 'added'
  const drop = useFileDrop(upload)
  const shown = papers?.filter((p) => matches(searchable(p), search)).sort(ORDERS[order].compare) ?? []
  const pages = papers?.reduce((sum, p) => sum + (p.page_count ?? 0), 0) ?? 0

  return (
    <div className="page" {...drop.handlers}>
      {drop.over && <DropVeil />}
      <header className="page-header">
        <h1>Papers</h1>
        {!!papers?.length && <p className="page-count">{plural(papers.length, 'paper')}{pages > 0 && `, ${plural(pages, 'page')}`}</p>}
        <input type="search" aria-label="Search papers" placeholder="Search papers" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Order" value={order} onChange={(e) => setOrder(e.target.value)}>
          {Object.entries(ORDERS).map(([key, { label }]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <div className="segmented icons" role="group" aria-label="View" style={{ '--at': view === 'list' ? 1 : 0, '--n': 2 } as CSSProperties}>
          <button type="button" aria-label="Covers" title="Covers" aria-pressed={view !== 'list'} onClick={() => setView('covers')}><LayoutGrid size={17} /></button>
          <button type="button" aria-label="List" title="List" aria-pressed={view === 'list'} onClick={() => setView('list')}><List size={17} /></button>
        </div>
        <AddPdf className="button primary" onFiles={upload} />
      </header>
      <div className="page-body">
        {uploads.filter((u) => u.state !== 'accepted').map((u) => (
          <Notice key={u.key} tone={u.state === 'rejected' ? 'error' : undefined}
            action={u.state === 'rejected' && (
              <>
                <button type="button" className="button" onClick={() => { dismissUpload(u.key); upload([u.file]) }}>Try again</button>
                <button type="button" className="button quiet" onClick={() => dismissUpload(u.key)}>Dismiss</button>
              </>
            )}>
            {u.file.name}: {u.error ?? <span className="working">Uploading</span>}
          </Notice>
        ))}
        {error && <Notice tone="error" action={<button className="button" onClick={() => refetch()}>Try again</button>}>{errorText(error)}</Notice>}
        {!isPending && !error && !papers?.length && (
          <div className="nothing">
            <span className="paper-pile" aria-hidden><span className="blank-page" /><span className="blank-page" /><span className="blank-page" /></span>
            <h2>No papers yet.</h2>
            <p>Add a PDF to search it and cite its pages. You can also drop files anywhere on this page.</p>
          </div>
        )}
        {!!papers?.length && !shown.length && <p className="empty-line">No papers match “{search}”.</p>}
        <ul className={`papers ${view === 'list' ? 'rows' : 'covers'}`}>{shown.map((p, i) => <PaperItem key={p.id} paper={p} index={i} />)}</ul>
      </div>
    </div>
  )
}

function PaperItem({ paper, index }: { paper: Paper; index: number }) {
  const navigate = useNavigate()
  const { openPdf, closePdf, pdf } = useWorkspace()
  const { retryPaper, deletePaper } = useActions()
  const details = [paper.authors, paper.year, paper.page_count && plural(paper.page_count, 'page')].filter(Boolean)
  const working = isIndexing(paper)
  const problem = retryPaper.error ?? deletePaper.error

  return (
    <li className={pdf?.paper.id === paper.id ? 'open' : undefined} style={{ '--i': Math.min(index, 12) } as CSSProperties}>
      <span className={`paper-stack ${(paper.page_count ?? 0) > 12 ? 'thick' : ''}`}><Cover paper={paper} scanning={working} /></span>
      <div className="paper-main">
        <button type="button" className="paper-title" title={paperName(paper)} onClick={() => openPdf({ paper, page: 1 })}>{paperName(paper)}</button>
        <p className="detail">
          {details.join(' · ')}
          {paper.arxiv_id && <> · <a href={`https://arxiv.org/abs/${paper.arxiv_id}`} target="_blank" rel="noreferrer">arXiv {paper.arxiv_id}</a></>}
          {paper.doi && <> · <a href={`https://doi.org/${paper.doi}`} target="_blank" rel="noreferrer">doi {paper.doi}</a></>}
        </p>
        {paper.status === 'failed' && <p className="error-text">{paper.error}</p>}
        {problem && <p className="error-text" role="alert">{errorText(problem)}</p>}
      </div>
      <span className={`status ${paper.status} ${working ? 'working' : ''}`} role="status">{STATUS[paper.status]}</span>
      <div className="row-actions">
        {paper.status === 'failed' && <button type="button" className="button" disabled={retryPaper.isPending} onClick={() => retryPaper.mutate(paper.id)}>Try again</button>}
        {paper.status === 'ready' && (
          <button type="button" className="button" aria-label={`Ask about ${paperName(paper)}`} onClick={() => navigate('/chat', { state: { all_papers: false, paper_ids: [paper.id] } })}>
            <MessageSquarePlus size={16} aria-hidden /> Ask
          </button>
        )}
        <ConfirmButton label={`Delete ${paperName(paper)}`} question="Delete this paper and its citations?" confirm="Delete" icon={<Trash2 size={16} />}
          onConfirm={() => deletePaper.mutate(paper.id, { onSuccess: () => pdf?.paper.id === paper.id && closePdf() })} />
      </div>
    </li>
  )
}
