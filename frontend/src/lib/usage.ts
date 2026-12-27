import { plural, type Budget } from './api'
import { STEP_NAMES } from './steps'

const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })

/** What the composer says about today's questions, or null when there is no daily limit. */
export function budgetLine(budget: Budget | undefined, time: (iso: string) => string = clock): string | null {
  if (!budget || budget.left === null) return null
  if (budget.left > 0) return `${plural(budget.left, 'question')} left today`
  return `No questions left today. You can ask again at ${time(budget.resets_at)}.`
}

export const outOfQuestions = (budget: Budget | undefined) => budget?.left === 0

/** "0.8 s", "34 s", "2 min 5 s", or a dash when there is nothing to show. */
export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '–'
  if (seconds < 10) return `${seconds.toFixed(1)} s`
  if (seconds < 120) return `${Math.round(seconds)} s`
  const s = Math.round(seconds)
  return `${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ''}`
}

export const stepName = (name: string) => STEP_NAMES[name] ?? name

export const percent = (part: number, whole: number) => (whole ? `${Math.round((100 * part) / whole)}%` : '–')

export const count = (n: number) => n.toLocaleString('en')
