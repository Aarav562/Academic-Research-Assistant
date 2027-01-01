import { plural, type AnswerTrace } from './api'

const CHOICES: Record<string, string> = {
  search_research_papers: 'Chose to search your papers',
  calculator: 'Chose to calculate',
  web_search: 'Chose to search the web',
  direct_llm: 'Chose to answer without searching',
}

/** The agent's log lines, reworded for readers. */
export function describeStep(step: string): string {
  const tool = step.match(/Classified task as `(\w+)`/)?.[1]
  if (tool) return CHOICES[tool] ?? 'Chose how to answer'
  const followUp = step.match(/Resolved follow-up[^:]*: "(.*)"/)?.[1]
  if (followUp) return `Read the question as “${followUp}”`
  const passages = step.match(/Retrieved (\d+) relevant passages/)?.[1]
  if (passages) return `Found ${plural(Number(passages), 'passage')}`
  const pages = step.match(/Retrieved (\d+) web sources/)?.[1]
  if (pages) return `Found ${plural(Number(pages), 'web page')}`
  const reworded = step.match(/Searched again as: "(.*)"/)?.[1]
  if (reworded) return `Found nothing relevant, so searched again for “${reworded}”`
  if (step.includes('No passage in the papers matches')) return 'Found no passage that matches the question'
  if (step.includes('Generated grounded answer')) return 'Wrote the answer'
  if (step.includes('Checked citations: ')) return step.replace(/^[^\w“"]+/, '').replace('Checked citations: ', 'Checked the citations: ')
  if (step.includes('Formulating direct response')) return 'Skipped the search'
  return step.replace(/^[^\w“"]+/, '').replaceAll('`', '')
}

/** The answer is written, so what's left is checking it. */
export const written = (steps: string[]) => steps.some((s) => s.includes('Generated grounded answer'))

/** What is happening right now, judged by the last finished step. */
export function progress(steps: string[], papers: number): string {
  const last = steps.at(-1) ?? ''
  if (last.includes('`search_research_papers`')) return papers ? `Searching ${plural(papers, 'paper')}` : 'Searching your papers'
  if (last.includes('`web_search`')) return 'Searching the web'
  if (last.includes('`calculator`')) return 'Calculating'
  if (last.includes('Generated grounded answer')) {
    return steps.some((s) => s.includes('`search_research_papers`')) ? 'Checking the citations' : 'Saving the answer'
  }
  if (last.includes('Checked citations')) return 'Saving the answer'
  return !last || last.includes('Resolved follow-up') ? 'Reading the question' : 'Writing the answer'
}

export const STEP_NAMES: Record<string, string> = {
  understand: 'Reading the question',
  choose: 'Choosing how to answer',
  tool: 'Searching',
  write: 'Writing the answer',
  check: 'Checking the citations',
}

const seconds = (s: number) => (s < 10 ? `${s.toFixed(1)} s` : `${Math.round(s)} s`)

/** One line on what an answer took, e.g. "Took 34 s: 5 model calls, 12,345 tokens, 10 s waiting for the model". */
export function traceSummary(trace: AnswerTrace): string {
  const parts = [plural(trace.model_calls, 'model call'), `${(trace.tokens_in + trace.tokens_out).toLocaleString('en')} tokens`]
  if (trace.waited >= 1) parts.push(`${seconds(trace.waited)} waiting for the model`)
  return `Took ${seconds(trace.seconds)}: ${parts.join(', ')}`
}

/** Each step with its time and what it did. Steps that were skipped, such as the check of an uncited answer, are left out. */
export function traceSteps(trace: AnswerTrace): string[] {
  return trace.steps.flatMap((step) => {
    const calls = trace.calls.filter((c) => c.step === step.name)
    const searches = trace.searches.filter((s) => s.step === step.name)
    if (!calls.length && !searches.length && step.seconds < 0.1) return []
    const detail = [
      ...searches.map((s) => `search, best match ${s.best === null ? 'none' : s.best.toFixed(2)}`),
      ...calls.map((c) => `${c.model}${c.tokens_in !== null ? `, ${((c.tokens_in ?? 0) + (c.tokens_out ?? 0)).toLocaleString('en')} tokens` : ''}${c.waited >= 1 ? `, waited ${seconds(c.waited)}` : ''}${c.error ? `, failed (${c.error})` : ''}`),
    ]
    return `${STEP_NAMES[step.name] ?? step.name}: ${seconds(step.seconds)}${detail.length ? ` (${detail.join('; ')})` : ''}`
  })
}
