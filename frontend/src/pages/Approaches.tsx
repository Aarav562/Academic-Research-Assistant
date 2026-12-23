import { FlaskConical, NotebookPen } from 'lucide-react'
import { CitationChip, EvidenceScope, Sources } from '../components/Answer'
import { ReadingPage } from '../components/Thinking'
import { ConfirmButton, Notice } from '../components/ui'
import { errorText, paperName, type Approach, type Citation, type Exploration } from '../lib/api'
import { shortDate } from '../lib/dates'
import { useActions, useExplorations } from '../lib/queries'
import { useWorkspace } from '../lib/workspace'

/** Every set of research approaches, newest first. Only the newest is open. */
export function Approaches() {
  const { data: explorations, error, refetch } = useExplorations()
  return (
    <div className="approaches">
      <div className="column">
        {error && <Notice tone="error" action={<button className="button" onClick={() => refetch()}>Try again</button>}>{errorText(error)}</Notice>}
        {explorations && !explorations.length && (
          <div className="nothing">
            <span className="card-pile" aria-hidden><i /><i /><i /></span>
            <h2>No approaches yet.</h2>
            <p>Select one or more notes in the map or the list, then choose “Explore research approaches”.</p>
          </div>
        )}
        {explorations?.map((e, i) => (
          <details key={e.id} className="exploration" open={i === 0}>
            <summary>{e.notes.filter((n) => n.selected).map((n) => n.name).join(', ')}</summary>
            <ExplorationBody exploration={e} />
          </details>
        ))}
      </div>
    </div>
  )
}

function ExplorationBody({ exploration: e }: { exploration: Exploration }) {
  const { retryExploration, deleteExploration } = useActions()
  if (e.status === 'pending') {
    return <div className="reply waiting"><ReadingPage /><p className="now" role="status"><span className="working">Searching your papers and writing approaches. This can take a minute</span></p></div>
  }
  const linked = e.notes.filter((n) => !n.selected)
  return (
    <>
      <div className="exploration-bar">
        <p className="detail">
          {shortDate(e.created_at)}
          {linked.length > 0 && ` · also used linked notes: ${linked.map((n) => n.name).join(', ')}`}
        </p>
        <ConfirmButton label="Delete" question="Delete these approaches?" confirm="Delete" onConfirm={() => deleteExploration.mutate(e.id)} />
      </div>
      {e.status === 'failed' ? (
        <Notice tone="error" action={<button type="button" className="button" disabled={retryExploration.isPending} onClick={() => retryExploration.mutate(e.id)}>Try again</button>}>
          {retryExploration.isError ? errorText(retryExploration.error) : e.error}
        </Notice>
      ) : e.approaches.map((a, i) => <ApproachView key={i} approach={a} citations={e.citations} />)}
    </>
  )
}

function ApproachView({ approach: a, citations }: { approach: Approach; citations: Citation[] }) {
  const { startNote } = useWorkspace()
  // A citation is gone when its paper was deleted. Then the fact has no support any more either.
  const source = (marker: number | null) => citations.find((c) => c.marker === marker)
  const used = citations.filter((c) => a.facts.some((f) => f.marker === c.marker))
  const save = () => startNote({
    title: a.question,
    body: [
      a.why,
      `Builds on:\n${a.facts.map((f) => {
        const c = source(f.marker)
        return `- ${f.text} (${c ? `${paperName(c.paper)}, p. ${c.page}` : 'no passage found'})`
      }).join('\n')}`,
      `To test:\n${a.test}`,
    ].join('\n\n'),
    citations: used,
  })
  return (
    <EvidenceScope>
      <article className="approach">
        <h3>{a.question}</h3>
        <p>{a.why}</p>
        <div className="approach-parts">
          <section>
            <h4>Builds on</h4>
            <ul className="facts">
              {a.facts.map((f, i) => {
                const c = source(f.marker)
                return <li key={i}>{f.text} {c ? <CitationChip citation={c} /> : <span className="gap">No passage found in your papers</span>}</li>
              })}
            </ul>
          </section>
          <section className="approach-test">
            <h4><FlaskConical size={16} aria-hidden /> How to test this hypothesis</h4>
            <p>{a.test}</p>
          </section>
        </div>
        {used.length > 0 && <Sources citations={used} />}
        <div className="reply-actions">
          <button type="button" className="button quiet" onClick={save}><NotebookPen size={15} aria-hidden /> Save as note</button>
        </div>
      </article>
    </EvidenceScope>
  )
}
