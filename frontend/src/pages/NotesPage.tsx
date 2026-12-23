import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Check, NotebookPen, Share2, Trash2, Waypoints } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useNavigate, useParams } from 'react-router'
import { Sources } from '../components/Answer'
import { CoverRow } from '../components/Cover'
import { ConfirmButton, Notice } from '../components/ui'
import { api, errorText, LINK_KINDS, paperName, plural, type Note } from '../lib/api'
import { shortDate } from '../lib/dates'
import { useActions, useLinks, useNotes } from '../lib/queries'
import { matches } from '../lib/search'
import { useWorkspace } from '../lib/workspace'

export const noteName = (note: Note) => note.title || note.body.split('\n')[0]!.slice(0, 80) || 'Untitled note'

/** The distinct papers or chats the notes refer to, for the filters. */
const options = (entries: { id: string; label: string }[]) =>
  [...new Map(entries.map((e) => [e.id, e])).values()].sort((a, b) => a.label.localeCompare(b.label))

export function NotesPage() {
  const { id } = useParams()
  const { data: notes, isPending, error, refetch } = useNotes()
  const { data: links = [] } = useLinks()
  const { setNoteOpen } = useWorkspace()
  const { importIdeas } = useActions()
  const [search, setSearch] = useState('')
  const [paper, setPaper] = useState('')
  const [chat, setChat] = useState('')
  const importInput = useRef<HTMLInputElement>(null)

  const all = notes ?? []
  const papers = options(all.flatMap((n) => n.citations.map((c) => ({ id: c.paper.id, label: paperName(c.paper) }))))
  const chats = options(all.flatMap((n) => (n.session ? [{ id: n.session.id, label: n.session.title }] : [])))
  const shown = all.filter((n) =>
    (!paper || n.citations.some((c) => c.paper.id === paper)) &&
    (!chat || n.session?.id === chat) &&
    matches(`${n.title} ${n.body}`, search))
  const selected = all.find((n) => n.id === id)

  return (
    <div className={`page split ${id ? 'showing-detail' : isPending || all.length ? '' : 'bare'}`}>
      <section className="list-pane" aria-label="All notes">
        <header className="page-header">
          <h1>Notes</h1>
          <input ref={importInput} type="file" accept="application/json,.json" hidden aria-label="Ideas file" onChange={(e) => { const f = e.target.files![0]; if (f) importIdeas.mutate(f); e.target.value = '' }} />
          <button type="button" className="button quiet" title="Import research_ideas.json from the old Streamlit app" onClick={() => importInput.current!.click()}>Import ideas</button>
          <button type="button" className="button" onClick={() => setNoteOpen(true)}><NotebookPen size={16} aria-hidden /> New note</button>
        </header>
        <div className="filters">
          <input type="search" aria-label="Search notes" placeholder="Search notes" value={search} onChange={(e) => setSearch(e.target.value)} />
          {papers.length > 0 && (
            <select aria-label="Filter by paper" value={paper} onChange={(e) => setPaper(e.target.value)}>
              <option value="">Any paper</option>
              {papers.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          )}
          {chats.length > 0 && (
            <select aria-label="Filter by chat" value={chat} onChange={(e) => setChat(e.target.value)}>
              <option value="">Any chat</option>
              {chats.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
            </select>
          )}
        </div>
        {importIdeas.isSuccess && (
          <Notice>{importIdeas.data.imported ? `${plural(importIdeas.data.imported, 'idea')} imported.` : 'Nothing new to import.'}{importIdeas.data.skipped > 0 && ` ${importIdeas.data.skipped} already here.`}</Notice>
        )}
        {importIdeas.isError && <Notice tone="error">{errorText(importIdeas.error)}</Notice>}
        {error && <Notice tone="error" action={<button className="button" onClick={() => refetch()}>Try again</button>}>{errorText(error)}</Notice>}
        {!isPending && !error && !all.length && (
          <div className="nothing">
            <span className="card-pile" aria-hidden><i /><i /><i /></span>
            <h2>No notes yet</h2>
            <p>Write one here, or add an answer from a chat.</p>
          </div>
        )}
        {all.length > 0 && !shown.length && <p className="empty-line">No notes match these filters.</p>}
        <ul className="note-list">
          {shown.map((n) => {
            const linked = links.filter((l) => l.source_id === n.id || l.target_id === n.id).length
            return (
              <li key={n.id}>
                <NavLink to={`/notes/${n.id}`}>
                  <span className="note-name truncate">{noteName(n)}</span>
                  {n.title && n.body && <span className="clamp detail">{n.body}</span>}
                  <span className="note-meta detail">
                    <span>{[shortDate(n.updated_at), n.citations.length > 0 && plural(n.citations.length, 'source')].filter(Boolean).join(' · ')}</span>
                    {linked > 0 && <span className="note-links" title={plural(linked, 'link')}><Waypoints size={14} aria-hidden /> {linked}<span className="visually-hidden"> {linked === 1 ? 'link' : 'links'}</span></span>}
                    <CoverRow papers={n.citations.map((c) => c.paper)} max={3} />
                  </span>
                </NavLink>
              </li>
            )
          })}
        </ul>
      </section>
      <section className="detail-pane" aria-label="Note">
        {selected ? <NoteEditor key={selected.id} note={selected} />
          : id && !isPending ? <p className="empty-line">This note no longer exists. <Link to="/notes">All notes</Link></p>
          : all.length > 0 && (
            <div className="nothing">
              <span className="card-pile" aria-hidden><i /><i /><i /></span>
              <p>Select a note to read or edit it.</p>
            </div>
          )}
      </section>
    </div>
  )
}

const SAVE_DELAY = 700

function NoteEditor({ note }: { note: Note }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const { updateNote, deleteNote } = useActions()
  const [title, setTitle] = useState(note.title)
  const [body, setBody] = useState(note.body)
  const saved = useRef({ title: note.title, body: note.body })
  const latest = useRef({ title, body })
  latest.current = { title, body }
  const deleted = useRef(false)

  const unsaved = title.trim() !== saved.current.title.trim() || body.trim() !== saved.current.body.trim()
  const blank = !title.trim() && !body.trim()
  const save = () => {
    const sent = latest.current
    updateNote.mutate({ id: note.id, ...sent }, { onSuccess: () => { saved.current = sent } })
  }

  // Saves after a pause in typing.
  useEffect(() => {
    if (!unsaved || blank) return
    const timer = setTimeout(save, SAVE_DELAY)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [title, body])

  // Leaving within that pause must not lose the last words.
  useEffect(() => {
    const flush = () => {
      const { title, body } = latest.current
      const changed = title.trim() !== saved.current.title.trim() || body.trim() !== saved.current.body.trim()
      if (changed && (title.trim() || body.trim()) && !deleted.current) {
        saved.current = latest.current
        client.setQueryData<Note[]>(['notes'], (all) => all?.map((n) => (n.id === note.id ? { ...n, title, body } : n)))
        return api(`notes/${note.id}`, { method: 'PATCH', json: { title, body }, keepalive: true }).catch(() => undefined)
      }
    }
    addEventListener('pagehide', flush)
    return () => {
      removeEventListener('pagehide', flush)
      void flush()
    }
  }, [note.id, client])

  return (
    <article className="note-editor">
      <div className="editor-bar">
        <Link to="/notes" className="button quiet back"><ArrowLeft size={16} aria-hidden /> All notes</Link>
        <span className="detail saved" role="status">{blank ? 'A note needs a title or some text.' : updateNote.isPending || unsaved ? <span className="working">Saving</span> : <><Check size={14} aria-hidden /> Saved</>}</span>
        <Link to="/graph" state={{ note: note.id }} className="button quiet"><Share2 size={15} aria-hidden /> Show in graph</Link>
        <ConfirmButton label="Delete note" question="Delete this note and its links?" confirm="Delete" icon={<Trash2 size={16} />}
          onConfirm={() => { deleted.current = true; deleteNote.mutate(note.id, { onSuccess: () => navigate('/notes'), onError: () => { deleted.current = false } }) }} />
      </div>
      {(updateNote.isError || deleteNote.isError) && (
        <Notice tone="error" action={updateNote.isError && <button type="button" className="button" onClick={save}>Try again</button>}>{errorText(updateNote.error ?? deleteNote.error)}</Notice>
      )}
      {/* A field that grows, so a long title can be read in full on a phone. It still is one line of text. */}
      <textarea className="note-title" aria-label="Title" placeholder="Title (optional)" rows={1} maxLength={300} value={title}
        onChange={(e) => setTitle(e.target.value.replace(/\s*\n\s*/g, ' '))} onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && e.preventDefault()} />
      <textarea className="note-body" aria-label="Note" placeholder="Write a note" value={body} onChange={(e) => setBody(e.target.value)} />
      {note.session && (
        <p className="detail">From the chat <Link to={`/chat/${note.session.id}${note.message ? `#m-${note.message.id}` : ''}`}>{note.session.title}</Link></p>
      )}
      {note.message && (
        <div className="attached">
          <div className="attached-label">
            <span>Attached answer</span>
            <button type="button" className="button quiet" onClick={() => updateNote.mutate({ id: note.id, message_id: null })}>Remove</button>
          </div>
          <p className="clamp">{note.message.content.replace(/\s?\[\d+\]/g, '')}</p>
        </div>
      )}
      <LinkedNotes note={note} />
      {note.citations.length > 0 && (
        <div className="attached">
          <div className="attached-label"><span>{plural(note.citations.length, 'source')}</span></div>
          <Sources citations={note.citations} onRemove={(c) => updateNote.mutate({ id: note.id, citation_ids: note.citations.filter((x) => x.id !== c.id).map((x) => x.id) })} />
        </div>
      )}
    </article>
  )
}

/** The notes this one is linked to, each with how it is related. */
function LinkedNotes({ note }: { note: Note }) {
  const { data: notes = [] } = useNotes()
  const { data: links = [] } = useLinks()
  const linked = links.flatMap((link) => {
    if (link.source_id !== note.id && link.target_id !== note.id) return []
    const outgoing = link.source_id === note.id
    const other = notes.find((n) => n.id === (outgoing ? link.target_id : link.source_id))
    return other ? { link, outgoing, other } : []
  })
  if (!linked.length) return null
  return (
    <div className="attached">
      <div className="attached-label"><span>{plural(linked.length, 'linked note')}</span></div>
      <ul>
        {linked.map(({ link, outgoing, other }) => (
          <li key={link.id}>
            <Link to={`/notes/${other.id}`} className="connection" data-kind={link.kind}>
              <span>{outgoing ? <>This note {LINK_KINDS[link.kind]} <strong>{noteName(other)}</strong></> : <><strong>{noteName(other)}</strong> {LINK_KINDS[link.kind]} this note</>}</span>
              <span className="detail">{link.reason}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}
