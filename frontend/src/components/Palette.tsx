import { FileText, MessageSquare, NotebookPen, Plus, Search, Share2, type LucideIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { paperName } from '../lib/api'
import { matches } from '../lib/search'
import { useChats, useNotes, usePapers } from '../lib/queries'
import { useWorkspace } from '../lib/workspace'
import { noteName } from '../pages/NotesPage'
import { Cover } from './Cover'
import type { PaperRef } from '../lib/api'

interface Entry {
  key: string
  group: string
  name: string
  text?: string // searched too, but not shown
  Icon: LucideIcon
  paper?: PaperRef
  open: () => void
}

const PER_GROUP = 5

export const paletteKeys = /Mac|iPhone|iPad/.test(navigator.userAgent) ? '⌘K' : 'Ctrl K'

/** Finds any paper, note or chat by name, and jumps to it. */
export function Palette({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const navigate = useNavigate()
  const { openPdf, setNoteOpen } = useWorkspace()
  const { data: papers = [] } = usePapers()
  const { data: notes = [] } = useNotes()
  const { data: chats = [] } = useChats()
  const [search, setSearch] = useState('')
  const [at, setAt] = useState(0)

  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    return () => element.close()
  }, [])

  const all: Entry[] = [
    { key: 'new-chat', group: 'Go to', name: 'New chat', Icon: Plus, open: () => navigate('/chat') },
    { key: 'new-note', group: 'Go to', name: 'New note', Icon: NotebookPen, open: () => setNoteOpen(true) },
    { key: 'papers', group: 'Go to', name: 'Papers', Icon: FileText, open: () => navigate('/papers') },
    { key: 'notes', group: 'Go to', name: 'Notes', Icon: NotebookPen, open: () => navigate('/notes') },
    { key: 'graph', group: 'Go to', name: 'Graph', Icon: Share2, open: () => navigate('/graph') },
    ...papers.map((p) => ({ key: p.id, group: 'Papers', name: paperName(p), text: `${p.authors ?? ''} ${p.year ?? ''} ${p.filename}`, Icon: FileText, paper: p, open: () => openPdf({ paper: p, page: 1 }) })),
    ...notes.map((n) => ({ key: n.id, group: 'Notes', name: noteName(n), text: n.body, Icon: NotebookPen, open: () => navigate(`/notes/${n.id}`) })),
    ...chats.map((c) => ({ key: c.id, group: 'Chats', name: c.title, Icon: MessageSquare, open: () => navigate(`/chat/${c.id}`) })),
  ]
  const found = ['Go to', 'Papers', 'Notes', 'Chats'].flatMap((group) =>
    all.filter((e) => e.group === group && matches(`${e.name} ${e.text ?? ''}`, search)).slice(0, search || group === 'Go to' ? PER_GROUP : 3))
  const current = Math.min(at, found.length - 1)

  const move = (to: number) => {
    setAt((to + found.length) % found.length)
    requestAnimationFrame(() => list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }))
  }
  const choose = (entry?: Entry) => {
    if (!entry) return
    onClose()
    entry.open()
  }

  return (
    <dialog ref={dialog} className="palette" aria-label="Search everything"
      onCancel={(e) => { e.preventDefault(); onClose() }} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="palette-inner">
        <label className="palette-field">
          <Search size={19} aria-hidden />
          <input role="combobox" aria-label="Search papers, notes and chats" aria-expanded aria-controls="palette-list" autoFocus
            aria-activedescendant={found[current] && `palette-${found[current].key}`} placeholder="Search papers, notes and chats"
            value={search} onChange={(e) => { setSearch(e.target.value); setAt(0) }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                e.preventDefault()
                if (found.length) move(current + (e.key === 'ArrowDown' ? 1 : -1))
              }
              if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                e.preventDefault()
                choose(found[current])
              }
            }} />
          <kbd>Esc</kbd>
        </label>
        <ul id="palette-list" role="listbox" aria-label="Results" ref={list}>
          {found.map((e, i) => (
            <li key={e.key} role="presentation">
              {e.group !== found[i - 1]?.group && <p className="palette-group" aria-hidden>{e.group}</p>}
              <div id={`palette-${e.key}`} role="option" aria-selected={i === current} className="palette-entry" onPointerMove={() => i !== current && setAt(i)} onClick={() => choose(e)}>
                {e.paper ? <Cover paper={e.paper} /> : <e.Icon size={17} aria-hidden />}
                <span className="truncate">{e.name}</span>
              </div>
            </li>
          ))}
        </ul>
        {!found.length && <p className="palette-none">Nothing matches “{search}”.</p>}
      </div>
    </dialog>
  )
}
