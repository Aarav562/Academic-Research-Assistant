import { Check } from 'lucide-react'
import { useEffect, useState } from 'react'
import { describeStep, progress } from '../lib/steps'

/** A page with a marker going over its lines: the papers are being read. */
export const ReadingPage = () => (
  <span className="reading-page" aria-hidden><i /><i /><i /><i /><i /><i /></span>
)

/** What the answer took so far, and what is happening right now. */
export function Thinking({ steps, papers, since }: { steps: string[]; papers: number; since: string }) {
  const elapsed = () => Math.max(0, Math.floor((Date.now() - new Date(since).getTime()) / 1000))
  const [seconds, setSeconds] = useState(elapsed)
  useEffect(() => {
    const timer = setInterval(() => setSeconds(elapsed()), 1000)
    return () => clearInterval(timer)
  }, [since])
  return (
    <div className="reply waiting">
      <ReadingPage />
      <div>
        <ol className="done-steps">
          {steps.map((s, i) => <li key={i}><Check size={14} aria-hidden /> {describeStep(s)}</li>)}
        </ol>
        <p className="now"><span className="working" role="status">{progress(steps, papers)}</span>{seconds > 2 && <span className="detail elapsed" aria-hidden>{seconds} s</span>}</p>
      </div>
    </div>
  )
}
