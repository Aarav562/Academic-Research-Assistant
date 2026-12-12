import { useQueryClient } from '@tanstack/react-query'
import { FileText, LogOut, MessageSquare, NotebookPen, Pencil, Plus, Share2, Trash2 } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import { NavLink, Outlet, useLocation, useMatch, useNavigate } from 'react-router'
import { api, type ChatSummary } from '../lib/api'
import { useActions, useChats, useMe } from '../lib/queries'
import { hasContent, useWorkspace } from '../lib/workspace'
import { NoteDrawer } from './NoteDrawer'
import { ConfirmButton, IconButton, useIsMobile } from './ui'

const PdfPanel = lazy(() => import('./PdfPanel'))

const DESTINATIONS = [
  { to: '/chat', label: 'Chat', Icon: MessageSquare },
  { to: '/papers', label: 'Papers', Icon: FileText },
  { to: '/notes', label: 'Notes', Icon: NotebookPen },
  { to: '/graph', label: 'Graph', Icon: Share2 },
]

export function ChatList({ onOpen }: { onOpen?: () => void }) {
  const { data: chats } = useChats()
  return <ul className="chat-list">{chats?.map((c) => <ChatItem key={c.id} chat={c} onOpen={onOpen} />)}</ul>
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
      <span className="truncate" title={user?.email}>{user?.email}</span>
      <IconButton label="Sign out" onClick={signOut}><LogOut size={16} /></IconButton>
    </div>
  )
}

export function Shell() {
  const { pdf, noteOpen, setNoteOpen, draft } = useWorkspace()
  const isMobile = useIsMobile()
  const { pathname } = useLocation()

  return (
    <div className={`shell ${pdf && !isMobile ? 'with-pdf' : ''} ${noteOpen && !isMobile ? 'with-note' : ''}`}>
      <nav className="sidebar" aria-label="Workspace">
        <ul className="destinations">
          {DESTINATIONS.map(({ to, label, Icon }) => (
            <li key={to}>
              <NavLink to={to} title={label}><Icon size={18} aria-hidden /><span>{label}</span></NavLink>
            </li>
          ))}
        </ul>
        <section className="recent" aria-label="Chats">
          <NavLink to="/chat" end className="new-chat" title="New chat"><Plus size={16} aria-hidden /><span>New chat</span></NavLink>
          <ChatList />
        </section>
        <Account />
      </nav>

      <main className="main">
        <Outlet />
        {!noteOpen && (
          <button type="button" className={`new-note ${pathname.startsWith('/chat') ? 'above-composer' : ''}`}
            aria-label={hasContent(draft) ? 'New note, draft kept' : 'New note'} title={hasContent(draft) ? 'Continue your draft' : 'New note'} onClick={() => setNoteOpen(true)}>
            <Plus size={22} aria-hidden />
            {hasContent(draft) && <span className="new-note-draft">Draft kept</span>}
          </button>
        )}
      </main>

      {pdf && <Suspense fallback={<div className="panel pdf-panel" />}><PdfPanel view={pdf} sheet={isMobile} /></Suspense>}
      {noteOpen && <NoteDrawer sheet={isMobile} />}
    </div>
  )
}
