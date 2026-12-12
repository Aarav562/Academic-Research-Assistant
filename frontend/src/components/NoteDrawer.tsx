import { useState } from 'react'
import { Link, useMatch } from 'react-router'
import { errorText, plural } from '../lib/api'
import { useActions, useChat } from '../lib/queries'
import { hasContent, mergeCitations, useWorkspace } from '../lib/workspace'
import { Sources } from './Answer'
import { ConfirmButton, Notice, Panel } from './ui'

export function NoteDrawer({ sheet }: { sheet: boolean }) {
  const { draft, setDraft, clearDraft, setNoteOpen } = useWorkspace()
  const { createNote } = useActions()
  const chatId = useMatch('/chat/:id')?.params.id
  const { data: chat } = useChat(chatId)
  const [savedId, setSavedId] = useState<string | null>(null)
  const here = chat ? { id: chat.id, title: chat.title } : null
  const latest = chat?.messages.findLast((m) => m.role === 'assistant' && m.status === 'complete')
  // A draft belongs to the chat it was started in, even if you move on to another one.
  const session = draft.session ?? (hasContent(draft) ? null : here)

  const write = (change: { title?: string; body?: string }) => {
    setSavedId(null)
    setDraft({ ...change, session: hasContent(draft) ? draft.session : here })
  }
  const save = () =>
    createNote.mutate(
      { title: draft.title, body: draft.body, session_id: draft.session?.id, message_id: draft.message?.id, citation_ids: draft.citations.map((c) => c.id) },
      { onSuccess: (note) => { clearDraft(); setSavedId(note.id) } },
    )
  const canSave = !!(draft.title.trim() || draft.body.trim())

  return (
    <Panel label="New note" className="note-panel" sheet={sheet} onClose={() => setNoteOpen(false)}>
      <form className="note-form" onSubmit={(e) => { e.preventDefault(); if (canSave && !createNote.isPending) save() }}
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) e.currentTarget.requestSubmit() }}>
        <div className="note-fields">
          <input className="note-title" aria-label="Title" placeholder="Title (optional)" maxLength={300} value={draft.title} onChange={(e) => write({ title: e.target.value })} />
          <textarea className="note-body" aria-label="Note" placeholder="Write a note" data-autofocus value={draft.body} onChange={(e) => write({ body: e.target.value })} />

          {draft.message ? (
            <div className="attached">
              <div className="attached-label">
                <span>Attached answer</span>
                <button type="button" className="button quiet" onClick={() => setDraft({ message: null })}>Remove</button>
              </div>
              <p className="clamp">{draft.message.content}</p>
            </div>
          ) : (
            latest && here && (
              <button type="button" className="button" onClick={() => {
                setSavedId(null)
                setDraft({ session: here, message: { id: latest.id, content: latest.content }, citations: mergeCitations(draft.citations, latest.citations) })
              }}>
                Attach the latest answer
              </button>
            )
          )}
          {draft.citations.length > 0 && (
            <div className="attached">
              <div className="attached-label"><span>{plural(draft.citations.length, 'source')}</span></div>
              <Sources citations={draft.citations.map((c, i) => ({ ...c, marker: i + 1 }))}
                onRemove={(c) => setDraft({ citations: draft.citations.filter((x) => x.id !== c.id) })} />
            </div>
          )}
          {session && <p className="detail">From the chat “{session.title}”</p>}
        </div>
        {createNote.isError && <Notice tone="error">The note wasn't saved. {errorText(createNote.error)}</Notice>}
        <footer className="note-actions">
          <button type="submit" className="button primary" disabled={!canSave || createNote.isPending}>{createNote.isPending ? 'Saving' : 'Save note'}</button>
          {hasContent(draft) && <ConfirmButton label="Discard" question="Discard this draft?" confirm="Discard" onConfirm={clearDraft} />}
          <span className="detail" role="status">{savedId && <>Saved. <Link to={`/notes/${savedId}`}>Open note</Link></>}</span>
        </footer>
      </form>
    </Panel>
  )
}
