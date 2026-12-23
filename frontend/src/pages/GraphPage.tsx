import { NotebookPen, Telescope, Waypoints } from 'lucide-react'
import { useState, type CSSProperties } from 'react'
import { Link as RouterLink, useLocation, useNavigate, useParams } from 'react-router'
import { Sources } from '../components/Answer'
import { GraphMap, type ViewProps } from '../components/GraphMap'
import { ConfirmButton, Notice } from '../components/ui'
import { errorText, LINK_KINDS, plural, type Link, type LinkKind, type Note } from '../lib/api'
import { useActions, useConnectNotes, useLinks, useNotes } from '../lib/queries'
import { useWorkspace } from '../lib/workspace'
import { Approaches } from './Approaches'
import { noteName } from './NotesPage'

const VIEWS = { map: 'Map', list: 'List', approaches: 'Approaches' } as const

type Selected = { link: string } | { notes: string[] }

export function GraphPage() {
  const notesQuery = useNotes()
  const linksQuery = useLinks()
  const connecting = useConnectNotes()
  const { setNoteOpen } = useWorkspace()
  const navigate = useNavigate()
  const param = useParams().view
  const view = param === 'list' || param === 'approaches' ? param : 'map'
  const { state } = useLocation()
  const [selected, setSelected] = useState<Selected>(() => ({ notes: (state as { note?: string } | null)?.note ? [state.note] : [] }))

  const notes = notesQuery.data ?? []
  const byId = new Map(notes.map((n) => [n.id, n]))
  const links = (linksQuery.data ?? []).filter((l) => byId.has(l.source_id) && byId.has(l.target_id))
  const selectedLink = 'link' in selected ? links.find((l) => l.id === selected.link) : undefined
  const selectedNotes = 'notes' in selected ? selected.notes.flatMap((id) => byId.get(id) ?? []) : []

  const selectNote = (id: string, add: boolean) =>
    setSelected((s) => {
      const current = 'notes' in s ? s.notes : []
      if (!add) return { notes: [id] }
      return { notes: current.includes(id) ? current.filter((x) => x !== id) : [...current, id] }
    })
  const selectLink = (id: string) => setSelected({ link: id })

  const running = connecting.status === 'pending'
  const details = view !== 'approaches' && !(notesQuery.isSuccess && !notes.length)

  const error = notesQuery.error ?? linksQuery.error
  return (
    <div className={`page graph-page ${details ? '' : 'reading'}`}>
      <section className="graph-main" aria-label="Connections between notes">
        <header className="page-header">
          <h1>Graph</h1>
          {view !== 'approaches' && notes.length > 1 && (
            <button type="button" className={`button primary connect ${running ? 'running' : ''}`} disabled={running} onClick={connecting.connect}><Waypoints size={17} aria-hidden /> Set up connections</button>
          )}
          <div className="segmented" role="group" aria-label="View" style={{ '--at': Object.keys(VIEWS).indexOf(view), '--n': 3 } as CSSProperties}>
            {Object.entries(VIEWS).map(([key, label]) => (
              <button key={key} type="button" aria-pressed={view === key} onClick={() => navigate(key === 'map' ? '/graph' : `/graph/${key}`)}>{label}</button>
            ))}
          </div>
        </header>
        {view !== 'approaches' && <ConnectStatus {...connecting} />}
        {view === 'approaches' ? <Approaches />
          : error ? <Notice tone="error">{errorText(error)}</Notice>
          : notesQuery.isSuccess && !notes.length ? (
            <div className="nothing">
              <span className="card-pile" aria-hidden><i /><i /><i /></span>
              <h2>No notes to connect yet.</h2>
              <p>Write two or more, and ARA can link the ones that are related.</p>
              <button type="button" className="button primary" onClick={() => setNoteOpen(true)}><NotebookPen size={16} aria-hidden /> New note</button>
            </div>
          )
          : !notesQuery.isSuccess || !linksQuery.isSuccess ? null // the layout needs both
          : view === 'map' ? <GraphMap notes={notes} links={links} selectedLink={selectedLink} selectedNotes={selectedNotes} onNote={selectNote} onLink={selectLink}
              onClear={() => setSelected({ notes: [] })} connecting={running} />
          : <GraphList notes={notes} links={links} byId={byId} selectedLink={selectedLink} selectedNotes={selectedNotes} onNote={selectNote} onLink={selectLink} />}
      </section>

      {details && <aside className="inspector" aria-label="Details">
        {selectedLink ? <LinkInspector key={selectedLink.id} link={selectedLink} byId={byId} onNote={(id) => selectNote(id, false)} onGone={() => setSelected({ notes: [] })} />
          : selectedNotes.length === 1 ? <NoteInspector key={selectedNotes[0]!.id} note={selectedNotes[0]!} links={links} byId={byId} onLink={selectLink} />
          : selectedNotes.length > 1 ? <SelectionInspector key={selectedNotes.map((n) => n.id).join()} selected={selectedNotes} />
          : notes.length > 0 && <Overview notes={notes} links={links} onNote={(id) => selectNote(id, false)} map={view === 'map'} />}
      </aside>}
    </div>
  )
}

/** What is worth looking at when nothing is selected. */
function Overview({ notes, links, onNote, map }: { notes: Note[]; links: Link[]; onNote: (id: string) => void; map: boolean }) {
  const count = (n: Note) => links.filter((l) => l.source_id === n.id || l.target_id === n.id).length
  const ranked = notes.map((n) => ({ note: n, count: count(n) })).sort((a, b) => b.count - a.count)
  const hubs = ranked.filter((r) => r.count > 1).slice(0, 4)
  const alone = ranked.filter((r) => !r.count)
  return (
    <>
      <h2>{plural(notes.length, 'note')}, {plural(links.length, 'link')}</h2>
      <p className="detail">
        {notes.length === 1 ? 'Write a second note to connect this one to.'
          : links.length ? 'Select a note or a link to see its evidence.'
          : '“Set up connections” compares your notes and links those that are related.'}
      </p>
      {hubs.length > 0 && (
        <>
          <h3>Most connected</h3>
          <ul className="hubs">
            {hubs.map(({ note, count }) => (
              <li key={note.id}><button type="button" onClick={() => onNote(note.id)}><span className="truncate">{noteName(note)}</span><span className="hub-bar" aria-hidden><i style={{ width: `${(count / hubs[0]!.count) * 100}%` }} /></span><span className="detail">{plural(count, 'link')}</span></button></li>
            ))}
          </ul>
        </>
      )}
      {links.length > 0 && alone.length > 0 && (
        <>
          <h3>Not linked yet</h3>
          <ul className="plain-list">{alone.slice(0, 5).map(({ note }) => <li key={note.id}><button type="button" className="text-button plain" onClick={() => onNote(note.id)}>{noteName(note)}</button></li>)}</ul>
          {alone.length > 5 && <p className="detail">and {alone.length - 5} more</p>}
        </>
      )}
      {map && notes.length > 1 && <p className="detail tip">Drag a note to move it, and scroll to zoom. To select several notes, Shift-click them or tick them in the list.</p>}
    </>
  )
}

function GraphList({ notes, links, byId, selectedLink, selectedNotes, onNote, onLink }: ViewProps & { byId: Map<string, Note> }) {
  return (
    <div className="graph-list">
      <h2>Links</h2>
      {links.length ? (
        <ul>
          {links.map((l) => (
            <li key={l.id}>
              <button type="button" className="connection" data-kind={l.kind} aria-pressed={l === selectedLink} onClick={() => onLink(l.id)}>
                <span><strong>{noteName(byId.get(l.source_id)!)}</strong> {LINK_KINDS[l.kind]} <strong>{noteName(byId.get(l.target_id)!)}</strong></span>
                <span className="detail">{l.reason}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : <p className="detail">No links yet.</p>}
      <h2>Notes</h2>
      <ul>
        {notes.map((n) => {
          const count = links.filter((l) => l.source_id === n.id || l.target_id === n.id).length
          return (
            <li key={n.id}>
              <label className="check">
                <input type="checkbox" checked={selectedNotes.includes(n)} onChange={() => onNote(n.id, true)} />
                <span>{noteName(n)} <span className="detail">{count ? plural(count, 'link') : 'not linked'}</span></span>
              </label>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function NoteInspector({ note, links, byId, onLink }: {
  note: Note; links: Link[]; byId: Map<string, Note>; onLink: (id: string) => void
}) {
  const own = links.filter((l) => l.source_id === note.id || l.target_id === note.id)
  return (
    <>
      <h2>{noteName(note)}</h2>
      {note.title && <p className="inspector-body">{note.body}</p>}
      <div className="inspector-actions">
        <RouterLink to={`/notes/${note.id}`} className="button">Open note</RouterLink>
        <ExploreButton notes={[note]} />
      </div>
      <h3>Evidence</h3>
      {note.citations.length ? <Sources citations={note.citations} /> : <p className="detail">No sources are attached to this note.</p>}
      <h3>Links</h3>
      {own.length ? (
        <ul className="inspector-links">
          {own.map((l) => {
            const outgoing = l.source_id === note.id
            const other = byId.get(outgoing ? l.target_id : l.source_id)!
            return (
              <li key={l.id}>
                <button type="button" className="connection" data-kind={l.kind} onClick={() => onLink(l.id)}>
                  <span>{outgoing ? <>{LINK_KINDS[l.kind]} <strong>{noteName(other)}</strong></> : <><strong>{noteName(other)}</strong> {LINK_KINDS[l.kind]} this note</>}</span>
                  <span className="detail">{l.reason}</span>
                </button>
              </li>
            )
          })}
        </ul>
      ) : <p className="detail">No links yet.</p>}
    </>
  )
}

function SelectionInspector({ selected }: { selected: Note[] }) {
  return (
    <>
      <h2>{plural(selected.length, 'note')} selected</h2>
      <ul className="plain-list">{selected.map((n) => <li key={n.id}>{noteName(n)}</li>)}</ul>
      <div className="inspector-actions"><ExploreButton notes={selected} /></div>
    </>
  )
}

function ExploreButton({ notes }: { notes: Note[] }) {
  const navigate = useNavigate()
  const { explore } = useActions()
  return (
    <>
      <button type="button" className="button primary" disabled={explore.isPending || notes.length > 10}
        onClick={() => explore.mutate(notes.map((n) => n.id), { onSuccess: () => navigate('/graph/approaches') })}>
        <Telescope size={16} aria-hidden /> Explore research approaches
      </button>
      {explore.isError && <Notice tone="error">{errorText(explore.error)}</Notice>}
      {notes.length > 10 && <p className="detail">Select up to 10 notes.</p>}
    </>
  )
}

function ConnectStatus({ status, error, progress }: ReturnType<typeof useConnectNotes>) {
  if (!status || !progress) return null
  const { compared, linked, remaining } = progress
  return (
    <div className="connect-status">
      {status === 'pending' && <span className="bar" aria-hidden><i style={{ transform: `scaleX(${compared ? compared / (compared + remaining) : 0.03})` }} /></span>}
      {error ? <Notice tone="error">{errorText(error)}{linked > 0 && ` ${plural(linked, 'link')} added before that.`}</Notice> : (
        <p className="detail" role="status">
          {status === 'pending' ? (
            <span className="working">{compared ? `Compared ${compared} of ${plural(compared + remaining, 'pair')} of similar notes, ${plural(linked, 'link')} added` : 'Comparing your notes'}</span>
          ) : linked ? `${plural(linked, 'link')} added. Select one to see its reason.`
            : compared ? `Compared ${plural(compared, 'pair')} of similar notes and found no new links.` : 'No new links. There are no similar notes left to compare.'}
        </p>
      )}
    </div>
  )
}

function LinkInspector({ link, byId, onNote, onGone }: { link: Link; byId: Map<string, Note>; onNote: (id: string) => void; onGone: () => void }) {
  const { updateLink, deleteLink } = useActions()
  const [editing, setEditing] = useState(false)
  const [kind, setKind] = useState(link.kind)
  const [reason, setReason] = useState(link.reason)
  const source = byId.get(link.source_id)!
  const target = byId.get(link.target_id)!
  const problem = updateLink.error ?? deleteLink.error

  return (
    <>
      <h2 className="link-sentence">
        <button type="button" className="text-button" onClick={() => onNote(source.id)}>{noteName(source)}</button>
        <span className="kind" data-kind={link.kind}>{LINK_KINDS[link.kind]}</span>
        <button type="button" className="text-button" onClick={() => onNote(target.id)}>{noteName(target)}</button>
      </h2>
      {editing ? (
        <form className="link-form" onSubmit={(e) => {
          e.preventDefault()
          updateLink.mutate({ id: link.id, kind, reason }, { onSuccess: () => setEditing(false) })
        }}>
          <label>Relationship
            <select value={kind} onChange={(e) => setKind(e.target.value as LinkKind)}>
              {Object.entries(LINK_KINDS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          </label>
          <label>Reason
            <textarea required rows={4} maxLength={2000} autoFocus value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <div className="inspector-actions">
            <button type="submit" className="button primary" disabled={!reason.trim() || updateLink.isPending}>Save</button>
            <button type="button" className="button quiet" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <>
          <h3>Reason</h3>
          <p className="inspector-body">{link.reason}</p>
          <p className="detail">{link.origin === 'manual' ? 'Linked by you' : 'Linked automatically'}</p>
          <div className="inspector-actions">
            <button type="button" className="button" onClick={() => setEditing(true)}>Edit</button>
            <ConfirmButton label="Delete link" question="Delete this link?" confirm="Delete" onConfirm={() => deleteLink.mutate(link.id, { onSuccess: onGone })} />
          </div>
        </>
      )}
      {problem && <Notice tone="error">{errorText(problem)}</Notice>}
      <h3>Evidence</h3>
      {[source, target].map((n) => (
        <div key={n.id} className="evidence-group">
          <p className="detail">{noteName(n)}</p>
          {n.citations.length ? <Sources citations={n.citations} /> : <p className="detail">No sources attached.</p>}
        </div>
      ))}
    </>
  )
}
