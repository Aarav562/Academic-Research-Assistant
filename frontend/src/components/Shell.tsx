import { useQueryClient } from '@tanstack/react-query'
import { FileText, Gauge, LogOut, MessageSquare, NotebookPen, Pencil, Plus, Search, Share2, Trash2 } from 'lucide-react'
import { lazy, Suspense, useEffect, useRef, useState, type CSSProperties } from 'react'
import { NavLink, Outlet, useLocation, useMatch, useNavigate } from 'react-router'
import { api, paperName, plural, type ChatSummary, type Paper } from '../lib/api'
import { byAge } from '../lib/dates'
import { isIndexing, useActions, useChats, useConnectNotes, useMe, useNotes, usePapers } from '../lib/queries'
import { toast } from '../lib/toast'
import { hasContent, useWorkspace } from '../lib/workspace'
import { NoteDrawer } from './NoteDrawer'
import { Palette, paletteKeys } from './Palette'
import { Toasts } from './Toasts'
import { ConfirmButton, IconButton, useIsMobile } from './ui'

const PdfPanel = lazy(() => import('./PdfPanel'))

const DESTINATIONS = [
  { to: '/chat', label: 'Chat', Icon: MessageSquare },
  { to: '/papers', label: 'Papers', Icon: FileText },
  { to: '/notes', label: 'Notes', Icon: NotebookPen },
  { to: '/graph', label: 'Graph', Icon: Share2 },
  { to: '/usage', label: 'Usage', Icon: Gauge },
]

export function ChatList({ onOpen }: { onOpen?: () => void }) {
  const { data: chats = [] } = useChats()
  return (
    <div className="chat-list">
      {byAge(chats).map((group) => (
        <section key={group.label}>
          <h2>{group.label}</h2>
          <ul>{group.items.map((c) => <ChatItem key={c.id} chat={c} onOpen={onOpen} />)}</ul>
        </section>
      ))}
    </div>
  )
}

function ChatItem({ chat, onOpen }: { chat: ChatSummary; onOpen?: () => void }) {
  const { updateChat, deleteChat } = useActions()
  const navigate = useNavigate()
  const isOpen = useMatch('/chat/:id')?.params.id === chat.id
  const [title, setTitle] = useState<string | null>(null)
  const rename = () => {
    if (title?.trim() && title.trim() !== chat.title) updateChat.mutate({ id: chat.id, title: title.trim() })
    setTitle(null)
  }
  if (title !== null) {
    return (
      <li>
        <input aria-label="Chat title" autoFocus maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} onBlur={rename}
          onKeyDown={(e) => {
            if (e.key === 'Enter') rename()
            if (e.key !== 'Escape') return
            e.stopPropagation()
            e.preventDefault()
            setTitle(null)
          }} />
      </li>
    )
  }
  return (
    <li className={isOpen ? 'open' : undefined}>
      <NavLink to={`/chat/${chat.id}`} className="truncate" title={chat.title} onClick={onOpen}>{chat.title}</NavLink>
      {isOpen && (
        <>
          <IconButton label="Rename chat" onClick={() => setTitle(chat.title)}><Pencil size={14} /></IconButton>
          <ConfirmButton label="Delete chat" question="Delete this chat? Its notes are kept." confirm="Delete" icon={<Trash2 size={14} />}
            onConfirm={() => deleteChat.mutate(chat.id, { onSuccess: () => navigate('/chat') })} />
        </>
      )}
    </li>
  )
}

export function Account() {
  const client = useQueryClient()
  const { data: user } = useMe()
  const signOut = async () => {
    await api('auth/logout', { method: 'POST' })
    client.clear()
    location.assign('/')
  }
  return (
    <div className="account">
      <span className="avatar" aria-hidden>{user?.email[0]}</span>
      <span className="truncate" title={user?.email}>{user?.email}</span>
      <IconButton label="Sign out" onClick={signOut}><LogOut size={16} /></IconButton>
    </div>
  )
}

/** Says so when papers or links are done while another page is open. The page itself shows its own progress. */
function useNews() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const here = useRef(pathname)
  here.current = pathname
  const { data: papers } = usePapers()
  const { status, progress } = useConnectNotes()
  const before = useRef<Paper[]>(undefined)
  const connecting = useRef(false)

  useEffect(() => {
    const waiting = before.current?.filter(isIndexing) ?? []
    before.current = papers
    if (/^\/(papers|chat)/.test(here.current)) return
    for (const { id } of waiting) {
      const paper = papers?.find((p) => p.id === id)
      if (paper?.status === 'ready') {
        toast(`“${paperName(paper)}” is ready.`, { action: { label: 'Ask about it', run: () => navigate('/chat', { state: { all_papers: false, paper_ids: [id] } }) } })
      }
      if (paper?.status === 'failed') toast(`“${paperName(paper)}” couldn't be indexed.`, { tone: 'error', action: { label: 'See why', run: () => navigate('/papers') } })
    }
  }, [papers, navigate])

  useEffect(() => {
    const finished = connecting.current && status !== 'pending'
    connecting.current = status === 'pending'
    if (!finished || here.current.startsWith('/graph')) return
    const action = { label: 'Open the graph', run: () => navigate('/graph') }
    if (status === 'error') toast('Connecting your notes stopped.', { tone: 'error', action })
    else toast(progress?.linked ? `${plural(progress.linked, 'link')} added between your notes.` : 'Your notes were compared. There are no new links.', { action })
  }, [status, progress, navigate])
}

const Logo = () => (
  <svg className="logo" viewBox="0 0 32 32" width="30" height="30" aria-hidden>
    <rect x="4" y="1" width="24" height="30" rx="3" fill="#fff" />
    <path d="M9 8.5h14M9 23.5h9" stroke="var(--desk)" strokeWidth="2.2" strokeLinecap="round" />
    <path className="logo-mark" d="M7 16h18" stroke="var(--evidence)" strokeWidth="7" />
    <path d="M9 16h14" stroke="var(--desk)" strokeWidth="2.2" strokeLinecap="round" />
  </svg>
)

export function Shell() {
  const { pdf, noteOpen, setNoteOpen, draft, searchOpen, setSearchOpen } = useWorkspace()
  const isMobile = useIsMobile()
  const { pathname } = useLocation()
  const { data: papers } = usePapers()
  const { data: notes } = useNotes()
  const counts: Record<string, number | undefined> = { '/papers': papers?.length, '/notes': notes?.length }
  const active = DESTINATIONS.findIndex(({ to }) => pathname.startsWith(to))
  useNews()

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== 'k' || !(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey) return
      e.preventDefault()
      setSearchOpen(true)
    }
    addEventListener('keydown', onKeyDown)
    return () => removeEventListener('keydown', onKeyDown)
  }, [setSearchOpen])

  return (
    <div className={`shell ${pdf && !isMobile ? 'with-pdf' : ''} ${noteOpen && !isMobile ? 'with-note' : ''}`}>
      <nav className="sidebar" aria-label="Workspace">
        <div className="brand"><Logo /><span>ARA</span></div>
        <button type="button" className="search-button" aria-label="Search everything" title={`Search everything (${paletteKeys})`} onClick={() => setSearchOpen(true)}>
          <Search size={17} aria-hidden /><span>Search</span><kbd>{paletteKeys}</kbd>
        </button>
        <ul className="destinations" style={{ '--at': active, '--n': DESTINATIONS.length } as CSSProperties}>
          {DESTINATIONS.map(({ to, label, Icon }) => (
            <li key={to}>
              <NavLink to={to} title={label}><Icon size={18} aria-hidden /><span>{label}</span>{!!counts[to] && <span className="count" aria-hidden>{counts[to]}</span>}</NavLink>
            </li>
          ))}
        </ul>
        <section className="recent" aria-label="Chats">
          <NavLink to="/chat" end className="new-chat" title="New chat"><Plus size={18} aria-hidden /><span>New chat</span></NavLink>
          <ChatList />
        </section>
        <Account />
      </nav>

      <main className="main">
        <Outlet />
        {!noteOpen && (
          <button type="button" className={`new-note ${pathname.startsWith('/chat') ? 'above-composer' : ''}`}
            aria-label={hasContent(draft) ? 'New note, draft kept' : 'New note'} title={hasContent(draft) ? 'Continue your draft' : 'New note'} onClick={() => setNoteOpen(true)}>
            <NotebookPen size={20} aria-hidden />
            {hasContent(draft) ? <span className="new-note-draft">Draft kept</span> : <span className="new-note-name" aria-hidden><span>New note</span></span>}
          </button>
        )}
      </main>

      {pdf && <Suspense fallback={<div className="panel pdf-panel" />}><PdfPanel view={pdf} sheet={isMobile} /></Suspense>}
      {noteOpen && <NoteDrawer sheet={isMobile} />}
      {searchOpen && <Palette onClose={() => setSearchOpen(false)} />}
      <Toasts />
    </div>
  )
}
