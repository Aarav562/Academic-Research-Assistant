import { useMemo, useState } from 'react'
import { Link as RouterLink } from 'react-router'
import { Sources } from '../components/Answer'
import { ConfirmButton, Notice } from '../components/ui'
import { errorText, LINK_KINDS, plural, type Link, type LinkKind, type Note } from '../lib/api'
import { layoutGraph, NODE } from '../lib/graphLayout'
import { useActions, useLinks, useNotes } from '../lib/queries'
import { useWorkspace } from '../lib/workspace'
import { noteName } from './NotesPage'

const KIND_LABELS: Record<LinkKind, string> = {
  same_dataset: 'same dataset',
  compares_methods: 'compares methods',
  addresses_limitation: 'addresses limitation',
  supports: 'supports',
  contradicts: 'contradicts',
}

type Selected = { link: string } | { notes: string[] }

export function GraphPage() {
  const notesQuery = useNotes()
  const linksQuery = useLinks()
  const { setNoteOpen } = useWorkspace()
  const [view, setView] = useState<'map' | 'list'>('map')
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

  const error = notesQuery.error ?? linksQuery.error
  return (
    <div className="page graph-page">
      <section className="graph-main" aria-label="Connections between notes">
        <header className="page-header">
          <h1>Graph</h1>
          <div className="segmented" role="group" aria-label="View">
            <button type="button" aria-pressed={view === 'map'} onClick={() => setView('map')}>Map</button>
            <button type="button" aria-pressed={view === 'list'} onClick={() => setView('list')}>List</button>
          </div>
        </header>
        {error ? <Notice tone="error">{errorText(error)}</Notice>
          : notesQuery.isSuccess && !notes.length ? (
            <div className="empty-line">
              <p>No notes to connect yet.</p>
              <button type="button" className="button" onClick={() => setNoteOpen(true)}>New note</button>
            </div>
          )
          : view === 'map' ? <GraphMap notes={notes} links={links} selectedLink={selectedLink} selectedNotes={selectedNotes} onNote={selectNote} onLink={selectLink} />
          : <GraphList notes={notes} links={links} byId={byId} selectedLink={selectedLink} selectedNotes={selectedNotes} onNote={selectNote} onLink={selectLink} />}
      </section>

      <aside className="inspector" aria-label="Details">
        {selectedLink ? <LinkInspector key={selectedLink.id} link={selectedLink} byId={byId} onNote={(id) => selectNote(id, false)} onGone={() => setSelected({ notes: [] })} />
          : selectedNotes.length === 1 ? <NoteInspector key={selectedNotes[0]!.id} note={selectedNotes[0]!} notes={notes} links={links} byId={byId} onLink={selectLink} />
          : selectedNotes.length > 1 ? <SelectionInspector key={selectedNotes.map((n) => n.id).join()} selected={selectedNotes} notes={notes} onLink={selectLink} />
          : notes.length > 0 && <p className="detail">{links.length ? 'Select a note or a link to see its evidence.' : 'Select a note to link it to another one.'} Shift-click to select several notes.</p>}
      </aside>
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
  // Only a change of the graph's shape moves things; editing a note or accepting a link doesn't.
  const shape = JSON.stringify([notes.map((n) => n.id).sort(), links.map((l) => [l.source_id, l.target_id]).sort()])
  const { positions, width, height } = useMemo(() => {
    const [ids, ends] = JSON.parse(shape) as [string[], [string, string][]]
    return layoutGraph(ids, ends.map(([source, target]) => ({ source, target })))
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
          const twins = links.filter((x) => [x.source_id, x.target_id].sort().join() === [l.source_id, l.target_id].sort().join())
          const label = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 + (twins.indexOf(l) - (twins.length - 1) / 2) * 20 }
          const text = KIND_LABELS[l.kind]
          return (
            <g key={l.id} className={`edge ${l.status} ${l === selectedLink ? 'selected' : ''} ${dim(touches(l))}`} role="button" tabIndex={0} aria-pressed={l === selectedLink}
              aria-label={`${noteName(notes.find((n) => n.id === l.source_id)!)} ${LINK_KINDS[l.kind]} ${noteName(notes.find((n) => n.id === l.target_id)!)}${l.status === 'suggested' ? ', suggested' : ''}`}
              {...onActivate(() => onLink(l.id))}>
              <polyline className="hit" points={`${a.x},${a.y} ${label.x},${label.y} ${b.x},${b.y}`} />
              <polyline className="line" points={`${a.x},${a.y} ${label.x},${label.y} ${b.x},${b.y}`} />
              <rect x={label.x - text.length * 3.2 - 6} y={label.y - 9} width={text.length * 6.4 + 12} height={18} rx={4} />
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
                <span className="detail">{l.status === 'suggested' && 'Suggested. '}{l.reason}</span>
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

function NoteInspector({ note, notes, links, byId, onLink }: {
  note: Note; notes: Note[]; links: Link[]; byId: Map<string, Note>; onLink: (id: string) => void
}) {
  const own = links.filter((l) => l.source_id === note.id || l.target_id === note.id)
  return (
    <>
      <h2>{noteName(note)}</h2>
      {note.title && <p className="inspector-body">{note.body}</p>}
      <RouterLink to={`/notes/${note.id}`} className="button">Open note</RouterLink>
      <h3>Evidence</h3>
      {note.citations.length ? <Sources citations={note.citations} /> : <p className="detail">No sources are attached to this note.</p>}
      <h3>Links</h3>
      {own.length > 0 && (
        <ul className="inspector-links">
          {own.map((l) => {
            const outgoing = l.source_id === note.id
            const other = byId.get(outgoing ? l.target_id : l.source_id)!
            return (
              <li key={l.id}>
                <button type="button" className="connection" onClick={() => onLink(l.id)}>
                  <span>{outgoing ? <>{LINK_KINDS[l.kind]} <strong>{noteName(other)}</strong></> : <><strong>{noteName(other)}</strong> {LINK_KINDS[l.kind]} this note</>}</span>
                  <span className="detail">{l.status === 'suggested' && 'Suggested. '}{l.reason}</span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {notes.length > 1 ? <LinkForm source={note} others={notes.filter((n) => n.id !== note.id)} onCreated={onLink} />
        : <p className="detail">Write a second note to link this one to.</p>}
    </>
  )
}

function SelectionInspector({ selected, notes, onLink }: { selected: Note[]; notes: Note[]; onLink: (id: string) => void }) {
  return (
    <>
      <h2>{plural(selected.length, 'note')} selected</h2>
      <ul className="plain-list">{selected.map((n) => <li key={n.id}>{noteName(n)}</li>)}</ul>
      {selected.length === 2 && <LinkForm source={selected[0]!} others={notes.filter((n) => n.id === selected[1]!.id)} onCreated={onLink} />}
    </>
  )
}

function LinkForm({ source, others, onCreated }: { source: Note; others: Note[]; onCreated: (id: string) => void }) {
  const { createLink } = useActions()
  const [target, setTarget] = useState(others.length === 1 ? others[0]!.id : '')
  const [kind, setKind] = useState<LinkKind>('compares_methods')
  const [reason, setReason] = useState('')
  return (
    <form className="link-form" onSubmit={(e) => {
      e.preventDefault()
      createLink.mutate({ source_id: source.id, target_id: target, kind, reason }, { onSuccess: (l) => onCreated(l.id) })
    }}>
      <label>This note
        <select value={kind} onChange={(e) => setKind(e.target.value as LinkKind)}>
          {Object.entries(LINK_KINDS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
      </label>
      <label>Other note
        <select required value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="" disabled>Choose a note</option>
          {others.map((n) => <option key={n.id} value={n.id}>{noteName(n)}</option>)}
        </select>
      </label>
      <label>Reason
        <textarea required rows={2} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      {createLink.isError && <Notice tone="error">{errorText(createLink.error)}</Notice>}
      <button type="submit" className="button" disabled={!target || !reason.trim() || createLink.isPending}>Link notes</button>
    </form>
  )
}

function LinkInspector({ link, byId, onNote, onGone }: { link: Link; byId: Map<string, Note>; onNote: (id: string) => void; onGone: () => void }) {
  const { updateLink, deleteLink } = useActions()
  const [editing, setEditing] = useState(false)
  const [kind, setKind] = useState(link.kind)
  const [reason, setReason] = useState(link.reason)
  const source = byId.get(link.source_id)!
  const target = byId.get(link.target_id)!
  const suggested = link.status === 'suggested'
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
          updateLink.mutate({ id: link.id, kind, reason, status: 'accepted' }, { onSuccess: () => setEditing(false) })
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
            <button type="submit" className="button primary" disabled={!reason.trim() || updateLink.isPending}>{suggested ? 'Save and accept' : 'Save'}</button>
            <button type="button" className="button quiet" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <>
          <h3>Reason</h3>
          <p className="inspector-body">{link.reason}</p>
          <p className="detail">{link.origin === 'manual' ? 'Linked by you' : suggested ? 'Suggested by the model, not accepted yet' : 'Suggested by the model, accepted by you'}</p>
          <div className="inspector-actions">
            {suggested && <button type="button" className="button primary" disabled={updateLink.isPending} onClick={() => updateLink.mutate({ id: link.id, status: 'accepted' })}>Accept</button>}
            <button type="button" className="button" onClick={() => setEditing(true)}>Edit</button>
            {suggested ? <button type="button" className="button quiet" onClick={() => updateLink.mutate({ id: link.id, status: 'dismissed' }, { onSuccess: onGone })}>Dismiss</button>
              : <ConfirmButton label="Delete link" question="Delete this link?" confirm="Delete" onConfirm={() => deleteLink.mutate(link.id, { onSuccess: onGone })} />}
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
