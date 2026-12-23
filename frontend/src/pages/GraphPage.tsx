import { useMemo, useRef, useState } from 'react'
import { Link as RouterLink, useNavigate, useParams } from 'react-router'
import { Sources } from '../components/Answer'
import { ConfirmButton, Notice } from '../components/ui'
import { errorText, LINK_KINDS, plural, type Link, type LinkKind, type Note } from '../lib/api'
import { labelWidth, layoutGraph, NODE, type Point } from '../lib/graphLayout'
import { useActions, useConnectNotes, useLinks, useNotes } from '../lib/queries'
import { useWorkspace } from '../lib/workspace'
import { Approaches } from './Approaches'
import { noteName } from './NotesPage'

const KIND_LABELS: Record<LinkKind, string> = {
  same_dataset: 'same dataset',
  compares_methods: 'compares methods',
  addresses_limitation: 'addresses limitation',
  supports: 'supports',
  contradicts: 'contradicts',
}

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
  const [selected, setSelected] = useState<Selected>({ notes: [] })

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

  // While links are being added the notes stay put. After that a new map untangles them all at once.
  const mapKey = connecting.status === 'pending' ? 'connecting' : 'settled'

  const error = notesQuery.error ?? linksQuery.error
  return (
    <div className={`page graph-page ${view === 'approaches' ? 'reading' : ''}`}>
      <section className="graph-main" aria-label="Connections between notes">
        <header className="page-header">
          <h1>Graph</h1>
          {view !== 'approaches' && notes.length > 1 && (
            <button type="button" className="button primary" disabled={connecting.status === 'pending'} onClick={connecting.connect}>Set up connections</button>
          )}
          <div className="segmented" role="group" aria-label="View">
            {Object.entries(VIEWS).map(([key, label]) => (
              <button key={key} type="button" aria-pressed={view === key} onClick={() => navigate(key === 'map' ? '/graph' : `/graph/${key}`)}>{label}</button>
            ))}
          </div>
        </header>
        {view !== 'approaches' && <ConnectStatus {...connecting} />}
        {view === 'approaches' ? <Approaches />
          : error ? <Notice tone="error">{errorText(error)}</Notice>
          : notesQuery.isSuccess && !notes.length ? (
            <div className="empty-line">
              <p>No notes to connect yet.</p>
              <button type="button" className="button" onClick={() => setNoteOpen(true)}>New note</button>
            </div>
          )
          : !notesQuery.isSuccess || !linksQuery.isSuccess ? null // the layout needs both
          : view === 'map' ? <GraphMap key={mapKey} notes={notes} links={links} selectedLink={selectedLink} selectedNotes={selectedNotes} onNote={selectNote} onLink={selectLink} />
          : <GraphList notes={notes} links={links} byId={byId} selectedLink={selectedLink} selectedNotes={selectedNotes} onNote={selectNote} onLink={selectLink} />}
      </section>

      {view !== 'approaches' && <aside className="inspector" aria-label="Details">
        {selectedLink ? <LinkInspector key={selectedLink.id} link={selectedLink} byId={byId} onNote={(id) => selectNote(id, false)} onGone={() => setSelected({ notes: [] })} />
          : selectedNotes.length === 1 ? <NoteInspector key={selectedNotes[0]!.id} note={selectedNotes[0]!} links={links} byId={byId} onLink={selectLink} />
          : selectedNotes.length > 1 ? <SelectionInspector key={selectedNotes.map((n) => n.id).join()} selected={selectedNotes} />
          : notes.length > 0 && (
            <p className="detail">
              {notes.length === 1 ? 'Write a second note to connect this one to.'
                : links.length ? 'Select a note or a link to see its evidence.'
                : '“Set up connections” compares your notes and links those that are related.'}
              {view === 'map' && notes.length > 1 && ' To select several notes, Shift-click them or tick them in the list.'}
            </p>
          )}
      </aside>}
    </div>
  )
}

interface ViewProps {
  notes: Note[]
  links: Link[]
  selectedLink?: Link
  selectedNotes: Note[]
  onNote: (id: string, add: boolean) => void
  onLink: (id: string) => void
}

const onActivate = (action: (shift: boolean) => void) => ({
  onClick: (e: React.MouseEvent) => action(e.shiftKey || e.ctrlKey || e.metaKey),
  onKeyDown: (e: React.KeyboardEvent) => {
    if (e.key !== 'Enter' && e.key !== ' ') return
    e.preventDefault()
    action(e.shiftKey)
  },
})

function GraphMap({ notes, links, selectedLink, selectedNotes, onNote, onLink }: ViewProps) {
  // Only a change of the graph's shape moves things; editing a note or a link's reason doesn't.
  // What moves starts from where it was, so deleting one link doesn't rearrange the rest.
  const shape = JSON.stringify([
    notes.map((n) => n.id).sort(),
    links.map((l) => [l.id, l.source_id, l.target_id, KIND_LABELS[l.kind]]).sort((a, b) => a[0]!.localeCompare(b[0]!)),
  ])
  const last = useRef<Map<string, Point>>(undefined)
  const { positions, width, height } = useMemo(() => {
    const [ids, edges] = JSON.parse(shape) as [string[], [string, string, string, string][]]
    const layout = layoutGraph(ids, edges.map(([id, source, target, label]) => ({ id, source, target, label })), last.current)
    last.current = layout.positions
    return layout
  }, [shape])

  const chosen = new Set(selectedLink ? [selectedLink.source_id, selectedLink.target_id] : selectedNotes.map((n) => n.id))
  const touches = (l: Link) => l === selectedLink || (!selectedLink && (chosen.has(l.source_id) || chosen.has(l.target_id)))
  const near = new Set([...chosen, ...links.filter(touches).flatMap((l) => [l.source_id, l.target_id])])
  const dim = (on: boolean) => (chosen.size && !on ? 'dim' : '')

  return (
    <div className="map">
      {/* Shrinks to fit, down to the point where labels stop being readable; then it scrolls. */}
      <svg width={width} height={height} style={{ minWidth: width * 0.75 }} viewBox={`0 0 ${width} ${height}`} role="group" aria-label={`${plural(notes.length, 'note')}, ${plural(links.length, 'link')}`}>
        {links.map((l) => {
          const a = positions.get(l.source_id)!
          const b = positions.get(l.target_id)!
          const label = positions.get(l.id)!
          const text = KIND_LABELS[l.kind]
          return (
            <g key={l.id} className={`edge ${l === selectedLink ? 'selected' : ''} ${dim(touches(l))}`} role="button" tabIndex={0} aria-pressed={l === selectedLink}
              aria-label={`${noteName(notes.find((n) => n.id === l.source_id)!)} ${LINK_KINDS[l.kind]} ${noteName(notes.find((n) => n.id === l.target_id)!)}`}
              {...onActivate(() => onLink(l.id))}>
              <polyline className="hit" points={`${a.x},${a.y} ${label.x},${label.y} ${b.x},${b.y}`} />
              <polyline className="line" points={`${a.x},${a.y} ${label.x},${label.y} ${b.x},${b.y}`} />
              <rect x={label.x - labelWidth(text) / 2} y={label.y - 9} width={labelWidth(text)} height={18} rx={4} />
              <text x={label.x} y={label.y} dominantBaseline="central" textAnchor="middle">{text}</text>
            </g>
          )
        })}
        {notes.map((n) => {
          const p = positions.get(n.id)!
          return (
            <g key={n.id} className={`node ${chosen.has(n.id) ? 'selected' : ''} ${dim(near.has(n.id))}`} role="button" tabIndex={0} aria-pressed={chosen.has(n.id)} aria-label={noteName(n)}
              transform={`translate(${p.x - NODE.width / 2} ${p.y - NODE.height / 2})`} {...onActivate((shift) => onNote(n.id, shift))}>
              <rect width={NODE.width} height={NODE.height} rx={6} />
              <foreignObject width={NODE.width} height={NODE.height}><div className="node-label"><span>{noteName(n)}</span></div></foreignObject>
            </g>
          )
        })}
      </svg>
    </div>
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
              <button type="button" className="connection" aria-pressed={l === selectedLink} onClick={() => onLink(l.id)}>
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
                <button type="button" className="connection" onClick={() => onLink(l.id)}>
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
        Explore research approaches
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
        <span>{LINK_KINDS[link.kind]}</span>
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
