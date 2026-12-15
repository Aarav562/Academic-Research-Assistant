import { plural } from './api'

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

/** What is happening right now, judged by the last finished step. */
export function progress(steps: string[], papers: number): string {
  const last = steps.at(-1) ?? ''
  if (last.includes('`search_research_papers`')) return papers ? `Searching ${plural(papers, 'paper')}` : 'Searching your papers'
  if (last.includes('`web_search`')) return 'Searching the web'
  if (last.includes('`calculator`')) return 'Calculating'
  if (last.includes('Generated grounded answer') && steps.some((s) => s.includes('`search_research_papers`'))) {
    return 'Checking the citations'
  }
  return !last || last.includes('Resolved follow-up') ? 'Reading the question' : 'Writing the answer'
}
