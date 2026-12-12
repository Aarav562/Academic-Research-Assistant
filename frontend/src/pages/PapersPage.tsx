import { MessageSquarePlus, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { ConfirmButton, IconButton, Notice } from '../components/ui'
import { errorText, paperName, plural, type Paper } from '../lib/api'
import { useActions, usePapers } from '../lib/queries'
import { useWorkspace } from '../lib/workspace'

const STATUS: Record<Paper['status'], string> = { queued: 'Waiting to index', processing: 'Indexing', ready: 'Ready', failed: 'Failed' }

const searchable = (p: Paper) => [p.title, p.filename, p.authors, p.year, p.doi, p.arxiv_id].filter(Boolean).join(' ').toLowerCase()

export function PapersPage() {
  const { data: papers, isPending, error, refetch } = usePapers()
  const { uploads, upload, dismissUpload } = useWorkspace()
  const [search, setSearch] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  const shown = papers?.filter((p) => words.every((w) => searchable(p).includes(w))) ?? []

  return (
    <div className="page">
      <header className="page-header">
        <h1>Papers</h1>
        <input type="search" aria-label="Search papers" placeholder="Search papers" value={search} onChange={(e) => setSearch(e.target.value)} />
        <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden aria-label="PDF files" onChange={(e) => { upload([...e.target.files!]); e.target.value = '' }} />
        <button type="button" className="button primary" onClick={() => input.current!.click()}>Add PDF</button>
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
            {u.file.name}: {u.error ?? 'Uploading'}
          </Notice>
        ))}
        {error && <Notice tone="error" action={<button className="button" onClick={() => refetch()}>Try again</button>}>{errorText(error)}</Notice>}
        {!isPending && !error && !papers?.length && <p className="empty-line">No papers yet. Add a PDF to search it and cite its pages.</p>}
        {!!papers?.length && !shown.length && <p className="empty-line">No papers match “{search}”.</p>}
        <ul className="papers">{shown.map((p) => <PaperRow key={p.id} paper={p} />)}</ul>
      </div>
    </div>
  )
}

function PaperRow({ paper }: { paper: Paper }) {
  const navigate = useNavigate()
  const { openPdf, closePdf, pdf } = useWorkspace()
  const { retryPaper, deletePaper } = useActions()
  const details = [paper.authors, paper.year, paper.page_count && plural(paper.page_count, 'page'), paper.title && paper.filename].filter(Boolean)
  const working = paper.status === 'queued' || paper.status === 'processing'
  const problem = retryPaper.error ?? deletePaper.error

  return (
    <li>
      <div className="paper-main">
        <button type="button" className="paper-title" onClick={() => openPdf({ paper, page: 1 })}>{paperName(paper)}</button>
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
          <IconButton label={`Ask about ${paperName(paper)}`} onClick={() => navigate('/chat', { state: { all_papers: false, paper_ids: [paper.id] } })}>
            <MessageSquarePlus size={17} />
          </IconButton>
        )}
        <ConfirmButton label={`Delete ${paperName(paper)}`} question="Delete this paper and its citations?" confirm="Delete" icon={<Trash2 size={16} />}
          onConfirm={() => deletePaper.mutate(paper.id, { onSuccess: () => pdf?.paper.id === paper.id && closePdf() })} />
      </div>
    </li>
  )
}
