import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

/** An answer as it is being written: the steps so far and the text so far. */
export interface Draft {
  steps: string[]
  text: string
}

/** One event of the stream: the steps if they changed, and either the whole text or the words added. */
export interface DraftEvent {
  steps?: string[]
  text?: string
  more?: string
}

export const applyEvent = (draft: Draft, event: DraftEvent): Draft => ({
  steps: event.steps ?? draft.steps,
  text: event.text ?? draft.text + (event.more ?? ''),
})

/**
 * Watch a pending reply being written (GET /api/chats/{chat}/messages/{message}/stream).
 * When it's done, the chat is read again for the saved answer with its checked citations.
 * ``onConnected`` says whether the stream is open, so the chat can be read less often meanwhile.
 */
export function useDraft(chatId: string | undefined, messageId: string | undefined, onConnected: (open: boolean) => void): Draft | undefined {
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState<{ messageId: string; draft: Draft }>()
  useEffect(() => {
    if (!chatId || !messageId) return
    const source = new EventSource(`/api/chats/${chatId}/messages/${messageId}/stream`)
    source.onopen = () => onConnected(true)
    source.onerror = () => onConnected(false) // the browser tries again by itself; reading the chat covers the gap
    source.onmessage = (e: MessageEvent<string>) =>
      setDraft((d) => ({ messageId, draft: applyEvent(d?.messageId === messageId ? d.draft : { steps: [], text: '' }, JSON.parse(e.data)) }))
    source.addEventListener('done', () => {
      source.close()
      onConnected(false)
      queryClient.invalidateQueries({ queryKey: ['chat', chatId] })
    })
    return () => {
      source.close()
      onConnected(false)
    }
  }, [chatId, messageId, onConnected, queryClient])
  return draft?.messageId === messageId ? draft?.draft : undefined
}
