import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, type Chat, type ChatSummary, type Exploration, type Link, type LinkKind, type Note, type Paper, type User } from './api'

export const useMe = () =>
  useQuery({ queryKey: ['me'], queryFn: () => api<User>('auth/me'), retry: (n, e) => !('status' in e && e.status === 401) && n < 2, staleTime: Infinity })

export const useStatus = () =>
  useQuery({
    queryKey: ['status'],
    queryFn: () => api<{ inference_ok: boolean; problem: string; max_upload_mb: number; voices: Record<string, string> | null }>('status'),
    refetchInterval: 30_000,
  })

export const isIndexing = (paper: Paper) => paper.status === 'queued' || paper.status === 'processing'

export const usePapers = () =>
  useQuery({
    queryKey: ['papers'],
    queryFn: () => api<Paper[]>('papers'),
    refetchInterval: (query) => (query.state.data?.some(isIndexing) ? 1500 : false),
  })

export const useChats = () => useQuery({ queryKey: ['chats'], queryFn: () => api<ChatSummary[]>('chats') })

export const isPending = (chat?: Chat) => chat?.messages.at(-1)?.status === 'pending'

export const useChat = (id?: string) =>
  useQuery({
    queryKey: ['chat', id],
    queryFn: () => api<Chat>(`chats/${id}`),
    enabled: !!id,
    refetchInterval: (query) => (isPending(query.state.data) ? 1000 : false),
  })

export const useNotes = () => useQuery({ queryKey: ['notes'], queryFn: () => api<Note[]>('notes') })

export const useLinks = () => useQuery({ queryKey: ['links'], queryFn: () => api<Link[]>('links') })

export const useExplorations = () =>
  useQuery({
    queryKey: ['explorations'],
    queryFn: () => api<Exploration[]>('explorations'),
    refetchInterval: (query) => (query.state.data?.some((e) => e.status === 'pending') ? 1500 : false),
  })

export interface NoteInput {
  title?: string
  body?: string
  session_id?: string | null
  message_id?: string | null
  citation_ids?: string[]
}

/** Writes go through here so that every list showing the changed thing is refreshed. */
export function useActions() {
  const client = useQueryClient()
  const refresh = (...keys: string[]) => Promise.all(keys.map((key) => client.invalidateQueries({ queryKey: [key] })))
  const storeChat = (chat: Chat) => {
    client.setQueryData(['chat', chat.id], chat)
    return refresh('chats')
  }

  return {
    createChat: useMutation({
      mutationFn: (settings: { all_papers: boolean; paper_ids: string[] }) => api<Chat>('chats', { json: settings }),
      onSuccess: storeChat,
    }),
    updateChat: useMutation({
      mutationFn: ({ id, ...json }: { id: string; title?: string; all_papers?: boolean; paper_ids?: string[] }) =>
        api<Chat>(`chats/${id}`, { method: 'PATCH', json }),
      onSuccess: storeChat,
    }),
    deleteChat: useMutation({
      mutationFn: (id: string) => api<void>(`chats/${id}`, { method: 'DELETE' }),
      onSuccess: () => refresh('chats', 'notes'),
    }),
    ask: useMutation({
      mutationFn: ({ id, content }: { id: string; content: string }) => api<Chat>(`chats/${id}/messages`, { json: { content } }),
      onSuccess: storeChat,
    }),
    retryAnswer: useMutation({
      mutationFn: ({ id, messageId }: { id: string; messageId: string }) =>
        api<Chat>(`chats/${id}/messages/${messageId}/retry`, { method: 'POST' }),
      onSuccess: storeChat,
    }),
    retryPaper: useMutation({
      mutationFn: (id: string) => api<Paper>(`papers/${id}/retry`, { method: 'POST' }),
      onSuccess: () => refresh('papers'),
    }),
    deletePaper: useMutation({
      mutationFn: (id: string) => api<void>(`papers/${id}`, { method: 'DELETE' }),
      onSuccess: () => refresh('papers', 'chat', 'notes', 'explorations'),
    }),
    createNote: useMutation({
      mutationFn: (json: NoteInput) => api<Note>('notes', { json }),
      onSuccess: () => refresh('notes'),
    }),
    updateNote: useMutation({
      mutationFn: ({ id, ...json }: NoteInput & { id: string }) => api<Note>(`notes/${id}`, { method: 'PATCH', json }),
      onSuccess: (note) =>
        client.setQueryData<Note[]>(['notes'], (notes) => notes?.map((n) => (n.id === note.id ? note : n))),
    }),
    deleteNote: useMutation({
      mutationFn: (id: string) => api<void>(`notes/${id}`, { method: 'DELETE' }),
      onSuccess: () => refresh('notes', 'links'),
    }),
    importIdeas: useMutation({
      mutationFn: async (file: File) => {
        try {
          return await api<{ imported: number; skipped: number }>('notes/import', { json: JSON.parse(await file.text()) })
        } catch (e) {
          if (e instanceof SyntaxError || (e instanceof ApiError && e.status === 422)) {
            throw new Error("This isn't a saved ideas file. Choose research_ideas.json from the old app's data folder.")
          }
          throw e
        }
      },
      onSuccess: () => refresh('notes'),
    }),
    createLink: useMutation({
      mutationFn: (json: { source_id: string; target_id: string; kind: LinkKind; reason: string }) => api<Link>('links', { json }),
      onSuccess: () => refresh('links'),
    }),
    updateLink: useMutation({
      mutationFn: ({ id, ...json }: { id: string; kind?: LinkKind; reason?: string; status?: 'accepted' | 'dismissed' }) =>
        api<Link>(`links/${id}`, { method: 'PATCH', json }),
      onSuccess: () => refresh('links'),
    }),
    suggestLinks: useMutation({
      mutationFn: (note_id?: string) => api<{ compared: number; suggested: number }>('links/suggest', { json: { note_id } }),
      onSettled: () => refresh('links'), // some may be stored even if it fails halfway
    }),
    explore: useMutation({
      mutationFn: (note_ids: string[]) => api<Exploration>('explorations', { json: { note_ids } }),
      onSuccess: () => refresh('explorations'),
    }),
    retryExploration: useMutation({
      mutationFn: (id: string) => api<Exploration>(`explorations/${id}/retry`, { method: 'POST' }),
      onSuccess: () => refresh('explorations'),
    }),
    deleteExploration: useMutation({
      mutationFn: (id: string) => api<void>(`explorations/${id}`, { method: 'DELETE' }),
      onSuccess: () => refresh('explorations'),
    }),
    deleteLink: useMutation({
      mutationFn: (id: string) => api<void>(`links/${id}`, { method: 'DELETE' }),
      onSuccess: () => refresh('links'),
    }),
  }
}
