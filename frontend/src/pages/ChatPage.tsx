import { Check, Copy, MessagesSquare, NotebookPen, Plus, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState, type DragEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { CitedText, Sources } from '../components/Answer'
import { inScope, PaperPicker, type Selection } from '../components/PaperPicker'
import { Account, ChatList } from '../components/Shell'
import { IconButton, Notice, Panel, useIsMobile } from '../components/ui'
import { askedAloud, ListenButton, MicButton, Player, RecordingRow, useDictation } from '../components/Voice'
import { errorText, paperName, plural, type Chat, type Message, type Paper } from '../lib/api'
import { isIndexing, isPending, useActions, useChat, usePapers, useStatus } from '../lib/queries'
import { describeStep, progress, traceSteps, traceSummary } from '../lib/steps'
import { useWorkspace } from '../lib/workspace'

const STARTERS = [
  'Summarise the main findings of each paper.',
  'How do the methods in these papers differ?',
  'Which research gaps do these papers leave open?',
]

export function ChatPage() {
  const { id } = useParams()
  return <Conversation key={id ?? 'new'} id={id} />
}

function Conversation({ id }: { id?: string }) {
  const navigate = useNavigate()
  const { hash, state } = useLocation()
  const chatQuery = useChat(id)
  const chat = chatQuery.data
  const { data: papers = [], isSuccess: papersLoaded } = usePapers()
  const { data: status } = useStatus()
  const { createChat, updateChat, ask } = useActions()
  const { uploads, upload, dismissUpload } = useWorkspace()
  const isMobile = useIsMobile()
  const [text, setText] = useState('')
  const [dragging, setDragging] = useState(false)
  const field = useRef<HTMLTextAreaElement>(null)
  const spoken = useRef(false) // a spoken question gets a spoken answer
  const dictation = useDictation((words) => {
    spoken.current = true
    setText((t) => (t.trim() ? `${t.trimEnd()} ${words}` : words))
    requestAnimationFrame(() => field.current?.focus())
  })
  // The selection of a chat that doesn't exist yet. Saved with the first question.
  const [unsaved, setUnsaved] = useState<Selection>(() => (state as Selection | null) ?? { all_papers: true, paper_ids: [] })

  const selection: Selection = chat ?? unsaved
  const scope = inScope(papers, selection)
  const ready = scope.filter((p) => p.status === 'ready')
  const waiting = scope.filter(isIndexing)
  const pending = isPending(chat)
  const sending = ask.isPending || createChat.isPending
  const canAsk = !!text.trim() && dictation.state === 'idle' && !pending && !sending && !(scope.length && !ready.length) && (!id || !!chat)

  const select = (s: Selection) => (id ? updateChat.mutate({ id, all_papers: s.all_papers, paper_ids: s.paper_ids }) : setUnsaved(s))
  const addFiles = (files: Iterable<File>) =>
    upload(files, (paper) => {
      // A paper added here should be part of this conversation.
      if (!selection.all_papers && !selection.paper_ids.includes(paper.id)) select({ all_papers: false, paper_ids: [...selection.paper_ids, paper.id] })
    })

  const send = async (content: string) => {
    try {
      const target = id ?? (await createChat.mutateAsync(unsaved)).id
      const asked = await ask.mutateAsync({ id: target, content })
      if (spoken.current) askedAloud.add(asked.messages.at(-1)!.id)
      spoken.current = false
      setText('')
      uploads.forEach((u) => papers.some((p) => p.id === u.paperId && p.status === 'ready') && dismissUpload(u.key))
      if (!id) navigate(`/chat/${target}`, { replace: true })
    } catch {
      // Shown above the composer; the question stays in the text field.
    }
  }

  // Bring the newest question to the top, or the message a note points to.
  const log = useRef<HTMLDivElement>(null)
  const questions = chat?.messages.filter((m) => m.role === 'user').length ?? 0
  const loaded = !!chat
  useEffect(() => {
    const target = hash ? log.current?.querySelector(hash) : [...(log.current?.querySelectorAll('.question') ?? [])].at(-1)
    target?.scrollIntoView({ block: 'start' })
  }, [loaded, questions, hash])

  // The New note button sits above the composer when there is no room beside it.
  const composer = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const observer = new ResizeObserver(() =>
      document.documentElement.style.setProperty('--composer-height', `${composer.current?.offsetHeight ?? 0}px`))
    observer.observe(composer.current!)
    return () => observer.disconnect()
  }, [])

  const failure = ask.error ?? createChat.error ?? updateChat.error
  return (
    <div className={`chat ${dragging ? 'dragging' : ''}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setDragging(true) } }}
      onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setDragging(false)}
      onDrop={(e: DragEvent) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files) }}
    >
      {isMobile && <ChatBar />}
      <h1 className="visually-hidden">{chat?.title ?? 'New chat'}</h1>
      <div className="log" ref={log}>
        <div className="column">
          {chatQuery.isError && (
            <Notice tone="error" action={<button className="button" onClick={() => chatQuery.refetch()}>Try again</button>}>{errorText(chatQuery.error)}</Notice>
          )}
          {!id && papersLoaded && !papers.some((p) => p.status !== 'failed') && !uploads.length && (
            <div className="empty">
              <p>Add a PDF, then ask about it. Citations open the paper at the cited page.</p>
              <AddPdf className="button primary" onFiles={addFiles} />
            </div>
          )}
          {!id && ready.length > 0 && (
            <ul className="starters" aria-label="Questions to start with">
              {STARTERS.map((q) => <li key={q}><button type="button" disabled={sending} onClick={() => send(q)}>{q}</button></li>)}
            </ul>
          )}
          {chat?.messages.map((m) => m.role === 'user'
            ? <h2 key={m.id} id={`m-${m.id}`} className="question">{m.content}</h2>
            : <Reply key={m.id} message={m} chat={chat} paperCount={ready.length} />)}
        </div>
      </div>

      <div className="composer column" ref={composer}>
        <UploadRows papers={papers} />
        {status && !status.inference_ok && <Notice tone="error">{status.problem} Questions and indexing won't work until it's back.</Notice>}
        {failure && <Notice tone="error">{errorText(failure)}</Notice>}
        {dictation.error && <Notice tone="error">{dictation.error}</Notice>}
        <form onSubmit={(e) => { e.preventDefault(); if (canAsk) send(text) }}>
          <textarea ref={field} aria-label="Question" rows={1} value={text} placeholder={chat?.messages.length ? 'Ask a follow-up' : 'Ask about your papers'}
            onChange={(e) => { setText(e.target.value); dictation.clearError(); spoken.current &&= !!e.target.value.trim() }}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form!.requestSubmit() } }} />
          {dictation.state === 'recording' || dictation.state === 'transcribing' ? <RecordingRow dictation={dictation} /> : <div className="composer-row">
            <AddPdf className="button quiet" onFiles={addFiles} />
            {papers.length > 0 && <PaperPicker papers={papers} selection={selection} onChange={select} />}
            <span className="detail composer-hint">
              {scope.length > 0 && !ready.length ? 'You can ask once a paper is ready.' : waiting.length > 0 && `${plural(waiting.length, 'paper')} still indexing, not searched yet`}
            </span>
            <MicButton dictation={dictation} disabled={pending || sending} />
            <button type="submit" className="button primary" disabled={!canAsk}>Ask</button>
          </div>}
        </form>
      </div>
    </div>
  )
}

/** Phones have no sidebar, so the way to other chats is here. */
function ChatBar() {
  const [listOpen, setListOpen] = useState(false)
  return (
    <header className="page-header chat-bar">
      <button type="button" className="button quiet" onClick={() => setListOpen(true)}><MessagesSquare size={17} aria-hidden /> All chats</button>
      <Link to="/chat" className="button quiet"><Plus size={17} aria-hidden /> New chat</Link>
      {listOpen && (
        <Panel label="Chats" className="chats-panel" sheet onClose={() => setListOpen(false)}>
          <div className="panel-body"><ChatList onOpen={() => setListOpen(false)} /></div>
          <Account />
        </Panel>
      )}
    </header>
  )
}

function AddPdf({ className, onFiles }: { className: string; onFiles: (files: File[]) => void }) {
  const input = useRef<HTMLInputElement>(null)
  return (
    <>
      <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden aria-label="PDF files"
        onChange={(e) => { onFiles([...e.target.files!]); e.target.value = '' }} />
      <button type="button" className={className} onClick={() => input.current!.click()}>Add PDF</button>
    </>
  )
}

function UploadRows({ papers }: { papers: Paper[] }) {
  const { uploads, upload, dismissUpload } = useWorkspace()
  const { retryPaper } = useActions()
  if (!uploads.length) return null
  return (
    <ul className="uploads" aria-label="Added papers" aria-live="polite">
      {uploads.map((u) => {
        const paper = papers.find((p) => p.id === u.paperId)
        const failed = u.state === 'rejected' || paper?.status === 'failed'
        const label = failed ? (u.error ?? paper?.error) : u.state === 'uploading' ? 'Uploading' : paper?.status === 'ready' ? 'Ready' : 'Indexing'
        return (
          <li key={u.key} className={failed ? 'failed' : undefined}>
            <span className="upload-name truncate">{paper ? paperName(paper) : u.file.name}</span>
            <span className={!failed && label !== 'Ready' ? 'upload-state working' : 'upload-state'}>{label}</span>
            {(paper ? failed : u.retryable) && (
              <button type="button" className="button quiet" onClick={() => {
                if (paper) return retryPaper.mutate(paper.id)
                dismissUpload(u.key)
                upload([u.file])
              }}>Try again</button>
            )}
            <IconButton label={`Hide ${u.file.name}`} onClick={() => dismissUpload(u.key)}><X size={15} /></IconButton>
          </li>
        )
      })}
    </ul>
  )
}

function Reply({ message, chat, paperCount }: { message: Message; chat: Chat; paperCount: number }) {
  const { attach } = useWorkspace()
  const { retryAnswer } = useActions()
  const [copied, setCopied] = useState(false)
  const [listening, setListening] = useState(false)
  const complete = message.status === 'complete'
  useEffect(() => {
    if (complete && askedAloud.delete(message.id)) setListening(true)
  }, [complete, message.id])
  const session = { id: chat.id, title: chat.title }

  if (message.status === 'pending') {
    return <p className="reply waiting" role="status"><span className="working">{progress(message.activities, paperCount)}</span></p>
  }
  if (message.status === 'failed') {
    return (
      <div className="reply" id={`m-${message.id}`}>
        <Notice tone="error" action={
          <button type="button" className="button" disabled={retryAnswer.isPending} onClick={() => retryAnswer.mutate({ id: chat.id, messageId: message.id })}>Try again</button>
        }>
          This question wasn't answered. {retryAnswer.isError ? errorText(retryAnswer.error) : message.error}
          {message.trace && <p className="detail">{traceSummary(message.trace)}</p>}
        </Notice>
      </div>
    )
  }
  return (
    <div className="reply" id={`m-${message.id}`}>
      <CitedText text={message.content} citations={message.citations} />
      {message.evidence === 'insufficient' && (
        <Notice>{paperCount ? `No answer found in ${paperCount === 1 ? 'this paper' : `these ${paperCount} papers`}. Try rephrasing, or choose other papers.` : 'There are no papers to search yet. Add a PDF and ask again.'}</Notice>
      )}
      {message.evidence === 'uncited' && <Notice>No passage cited. Check this answer against the papers.</Notice>}
      {message.evidence === 'general' && <Notice>Answered without searching your papers.</Notice>}
      {message.checks?.status === 'unchecked' && (
        <Notice>The citations weren’t checked{message.checks.reason ? `: ${message.checks.reason.charAt(0).toLowerCase()}${message.checks.reason.slice(1)}` : '.'}</Notice>
      )}
      {message.checks && message.checks.unsupported.length > 0 && (
        <Notice>
          {message.checks.unsupported.length === 1 ? 'This sentence isn’t' : 'These sentences aren’t'} backed by the passage it cited, so the citation was removed. Check {message.checks.unsupported.length === 1 ? 'it' : 'them'} against the papers.
          <ul className="unsupported">
            {message.checks.unsupported.map((u, i) => <li key={i}>“{u.sentence}” <span className="detail">{u.problem}</span></li>)}
          </ul>
        </Notice>
      )}
      {message.citations.length > 0 && (
        <Sources citations={message.citations} onAdd={(c) => attach({ citations: [c], session })} />
      )}
      {message.web_sources.length > 0 && (
        <ul className="web-sources">
          {message.web_sources.map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a> <span className="detail">{new URL(s.url).hostname}</span></li>)}
        </ul>
      )}
      <div className="reply-actions">
        <button type="button" className="button quiet" onClick={() => attach({ message, citations: message.citations, session })}>
          <NotebookPen size={15} aria-hidden /> Add to note
        </button>
        <button type="button" className="button quiet" onClick={async () => {
          await navigator.clipboard.writeText(message.content)
          setCopied(true)
          setTimeout(() => setCopied(false), 2000)
        }}>
          {copied ? <Check size={15} aria-hidden /> : <Copy size={15} aria-hidden />} {copied ? 'Copied' : 'Copy'}
        </button>
        {!listening && <ListenButton onClick={() => setListening(true)} />}
        <details className="steps">
          <summary>Steps</summary>
          <ol>{message.activities.map((a, i) => <li key={i}>{describeStep(a)}</li>)}</ol>
          {message.trace && (
            <div className="trace">
              <p>{traceSummary(message.trace)}</p>
              <ul>{traceSteps(message.trace).map((line, i) => <li key={i}>{line}</li>)}</ul>
            </div>
          )}
        </details>
      </div>
      {listening && <Player messageId={message.id} onClose={() => setListening(false)} />}
    </div>
  )
}
