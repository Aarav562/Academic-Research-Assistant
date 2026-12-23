import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, ApiError, errorText, type Citation, type Message, type Paper, type PaperRef } from './api'

/** A note being written. It is kept in this browser until it is saved or discarded. */
export interface Draft {
  title: string
  body: string
  session: { id: string; title: string } | null
  message: { id: string; content: string } | null
  citations: Citation[]
}

const EMPTY_DRAFT: Draft = { title: '', body: '', session: null, message: null, citations: [] }
export const hasContent = (d: Draft) => !!(d.title.trim() || d.body.trim() || d.message || d.citations.length)

export interface PdfView {
  paper: PaperRef
  page: number
  citation?: Citation
}

export interface Upload {
  key: string
  file: File
  state: 'uploading' | 'rejected' | 'accepted'
  error?: string
  /** Sending the same file again could work: the problem was the connection or the server, not the file. */
  retryable?: boolean
  paperId?: string
}

interface Workspace {
  pdf: PdfView | null
  openPdf: (view: PdfView) => void
  closePdf: () => void
  noteOpen: boolean
  setNoteOpen: (open: boolean) => void
  searchOpen: boolean
  setSearchOpen: (open: boolean) => void
  draft: Draft
  setDraft: (change: Partial<Draft>) => void
  clearDraft: () => void
  /** Adds an answer or a citation to the draft and opens the drawer. */
  attach: (what: { message?: Message; citations: Citation[]; session: Draft['session'] }) => void
  /** Puts text and its sources into the draft, after anything already written there. */
  startNote: (note: { title: string; body: string; citations: Citation[] }) => void
  uploads: Upload[]
  upload: (files: Iterable<File>, onAccepted?: (paper: Paper) => void) => void
  dismissUpload: (key: string) => void
}

const Context = createContext<Workspace | null>(null)

export function useWorkspace() {
  const value = useContext(Context)
  if (!value) throw new Error('useWorkspace needs a WorkspaceProvider')
  return value
}

function readDraft(key: string): Draft {
  try {
    return { ...EMPTY_DRAFT, ...JSON.parse(localStorage.getItem(key) ?? '{}') }
  } catch {
    return EMPTY_DRAFT
  }
}

export function mergeCitations(a: Citation[], b: Citation[]) {
  const seen = new Set<string>()
  return [...a, ...b].filter((c) => {
    const key = `${c.paper.id}|${c.page}|${c.excerpt}`
    return !seen.has(key) && !!seen.add(key)
  })
}

export function WorkspaceProvider({ userId, children }: { userId: string; children: ReactNode }) {
  const client = useQueryClient()
  const draftKey = `ara-draft-${userId}`
  const [pdf, setPdf] = useState<PdfView | null>(null)
  const [noteOpen, setNoteOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [draft, replaceDraft] = useState(() => readDraft(draftKey))
  const [uploads, setUploads] = useState<Upload[]>([])

  useEffect(() => {
    if (hasContent(draft)) localStorage.setItem(draftKey, JSON.stringify(draft))
    else localStorage.removeItem(draftKey)
  }, [draft, draftKey])

  const setDraft = useCallback((change: Partial<Draft>) => replaceDraft((d) => ({ ...d, ...change })), [])
  const clearDraft = useCallback(() => replaceDraft(EMPTY_DRAFT), [])

  const attach = useCallback<Workspace['attach']>(({ message, citations, session }) => {
    replaceDraft((d) => ({
      ...d,
      session: message ? session : (d.session ?? session),
      message: message ? { id: message.id, content: message.content } : d.message,
      citations: mergeCitations(d.citations, citations),
    }))
    setNoteOpen(true)
  }, [])

  const startNote = useCallback<Workspace['startNote']>(({ title, body, citations }) => {
    replaceDraft((d) => ({
      ...d,
      title: d.title || (d.body.trim() ? '' : title),
      body: d.body.trim() ? `${d.body.trimEnd()}\n\n${title}\n${body}` : body,
      citations: mergeCitations(d.citations, citations),
    }))
    setNoteOpen(true)
  }, [])

  const upload = useCallback<Workspace['upload']>(
    (files, onAccepted) => {
      for (const file of files) {
        const key = `${Date.now()}-${Math.random()}` // randomUUID() only exists on HTTPS pages
        const change = (c: Partial<Upload>) => setUploads((all) => all.map((u) => (u.key === key ? { ...u, ...c } : u)))
        setUploads((all) => [...all.filter((u) => !(u.state === 'rejected' && u.file.name === file.name)), { key, file, state: 'uploading' }])
        const form = new FormData()
        form.append('file', file)
        api<Paper>('papers', { form }).then(
          async (paper) => {
            await client.invalidateQueries({ queryKey: ['papers'] })
            // The same file added twice is one paper, so it gets one row.
            setUploads((all) => all.filter((u) => u.key === key || u.paperId !== paper.id))
            change({ state: 'accepted', paperId: paper.id })
            onAccepted?.(paper)
          },
          (error) => change({ state: 'rejected', error: errorText(error), retryable: !(error instanceof ApiError && error.status >= 400 && error.status < 500) }),
        )
      }
    },
    [client],
  )
  const dismissUpload = useCallback((key: string) => setUploads((all) => all.filter((u) => u.key !== key)), [])

  const value = useMemo<Workspace>(
    () => ({
      pdf, openPdf: setPdf, closePdf: () => setPdf(null),
      noteOpen, setNoteOpen, searchOpen, setSearchOpen, draft, setDraft, clearDraft, attach, startNote,
      uploads, upload, dismissUpload,
    }),
    [pdf, noteOpen, searchOpen, draft, setDraft, clearDraft, attach, startNote, uploads, upload, dismissUpload],
  )
  return <Context value={value}>{children}</Context>
}
