export type PaperStatus = 'queued' | 'processing' | 'ready' | 'failed'

export interface PaperRef {
  id: string
  filename: string
  title: string | null
  authors: string | null
  year: number | null
}

export interface Paper extends PaperRef {
  status: PaperStatus
  error: string | null
  page_count: number | null
  doi: string | null
  arxiv_id: string | null
  size_bytes: number
  created_at: string
}

export interface Citation {
  id: string
  marker: number
  paper: PaperRef
  page: number
  section: string
  excerpt: string
}

export type Evidence = 'cited' | 'uncited' | 'insufficient' | 'web' | 'calculation' | 'general'

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: 'pending' | 'complete' | 'failed'
  error: string | null
  evidence: Evidence | null
  activities: string[]
  web_sources: { title: string; url: string }[]
  checks: AnswerChecks | null
  trace?: AnswerTrace | null
  citations: Citation[]
  created_at: string
}

/** What answering took, recorded on the server. */
export interface AnswerTrace {
  seconds: number
  steps: { name: string; seconds: number }[]
  calls: { step: string; model: string; seconds: number; waited: number; tokens_in: number | null; tokens_out: number | null; error: string | null }[]
  searches: { step: string; query: string; passages: number; best: number | null; seconds: number }[]
  model_calls: number
  tokens_in: number
  tokens_out: number
  waited: number
}

/** Questions asked today. left and limit are null when there is no daily limit. */
export interface Budget {
  limit: number | null
  asked: number
  left: number | null
  resets_at: string
}

/** Figures added up from the traces of this account's answers (api/usage.py). */
export interface UsageSummary {
  days: number
  since: string
  answers: number
  failed: number
  traced: number
  seconds: { median: number | null; p90: number | null }
  tokens: { in: number; out: number; per_answer: number | null }
  model_calls: number
  waited: { answers: number; seconds: number }
  fell_back: number
  steps: { name: string; seconds: number; share: number }[]
  models: { model: string; calls: number; failed: number; tokens: number }[]
  checks: { checked: number; flagged: number; unchecked: number; rewritten: number }
  evidence: Record<string, number>
  failures: { reason: string; count: number }[]
  by_day: { date: string; answers: number; failed: number; tokens: number; median_seconds: number | null }[]
  budget: Budget
}

/** What checking an answer's citations found before it was saved. */
export interface AnswerChecks {
  status: 'checked' | 'unchecked'
  reason?: string
  claims: number
  unsupported: { sentence: string; problem: string }[]
  recited?: number
  rewritten: boolean
}

export interface ChatSummary {
  id: string
  title: string
  updated_at: string
}

export interface Chat extends ChatSummary {
  all_papers: boolean
  paper_ids: string[]
  messages: Message[]
}

export interface Note {
  id: string
  title: string
  body: string
  session: { id: string; title: string } | null
  message: { id: string; content: string } | null
  citations: Citation[]
  created_at: string
  updated_at: string
}

export const LINK_KINDS = {
  same_dataset: 'uses the same dataset as',
  compares_methods: 'compares methods with',
  addresses_limitation: 'addresses a limitation in',
  supports: 'supports',
  contradicts: 'contradicts',
} as const
export type LinkKind = keyof typeof LINK_KINDS

export interface Link {
  id: string
  source_id: string
  target_id: string
  kind: LinkKind
  reason: string
  origin: 'manual' | 'ai'
  similarity: number | null
}

export interface Approach {
  question: string
  why: string
  test: string
  /** marker points at a citation. null: no passage in the papers states this. */
  facts: { text: string; marker: number | null }[]
}

export interface Exploration {
  id: string
  status: 'pending' | 'complete' | 'failed'
  error: string | null
  notes: { id: string; name: string; selected: boolean }[]
  approaches: Approach[]
  citations: Citation[]
  created_at: string
}

export interface User {
  id: string
  email: string
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

export async function api<T>(path: string, options: { method?: string; json?: unknown; form?: FormData; keepalive?: boolean } = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/${path}`, {
      method: options.method ?? (options.json !== undefined || options.form ? 'POST' : 'GET'),
      headers: options.json !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: options.form ?? (options.json !== undefined ? JSON.stringify(options.json) : undefined),
      keepalive: options.keepalive,
    })
  } catch {
    throw new ApiError("Can't reach the server. Check your connection.", 0)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new ApiError(typeof body?.detail === 'string' ? body.detail : `The server returned an error (${response.status}).`, response.status)
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

export const paperName = (paper: PaperRef) => paper.title || paper.filename

export const errorText = (error: unknown) => (error instanceof Error ? error.message : 'Something went wrong.')

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
