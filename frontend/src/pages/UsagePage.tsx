import type { CSSProperties, ReactNode } from 'react'
import { Notice } from '../components/ui'
import { errorText, plural, type UsageSummary } from '../lib/api'
import { useUsageSummary } from '../lib/queries'
import { useStored } from '../lib/stored'
import { count, duration, percent, stepName } from '../lib/usage'

const PERIODS = [7, 30, 90]

const dayLabel = (date: string) => new Date(`${date}T12:00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' })

function Tile({ label, value, detail }: { label: string; value: ReactNode; detail?: ReactNode }) {
  return (
    <div className="usage-tile">
      <dt>{label}</dt>
      <dd className="usage-value">{value}</dd>
      {detail && <dd className="detail">{detail}</dd>}
    </div>
  )
}

/** Where answering time goes, one bar per step. Bars are in one colour: they show size, not kinds. */
function Steps({ steps }: { steps: UsageSummary['steps'] }) {
  const longest = Math.max(...steps.map((s) => s.seconds), 0.001)
  return (
    <ul className="usage-bars">
      {steps.map((s) => (
        <li key={s.name} title={`${stepName(s.name)}: ${duration(s.seconds)} in all, ${Math.round(s.share * 100)}% of the time`}>
          <span className="usage-bar-label">{stepName(s.name)}</span>
          <span className="usage-bar-track"><span className="usage-bar" style={{ '--size': s.seconds / longest } as CSSProperties} /></span>
          <span className="usage-bar-value">{Math.round(s.share * 100)}%</span>
        </li>
      ))}
    </ul>
  )
}

function Figures({ data }: { data: UsageSummary }) {
  const { checks } = data
  const busyDays = data.by_day.filter((d) => d.answers > 0).reverse() // newest first; empty days would be rows of zeros
  return (
    <>
      <dl className="usage-tiles">
        <Tile label="Answers" value={count(data.answers)}
          detail={data.failed ? `${plural(data.failed, 'failed answer')} (${percent(data.failed, data.answers)})` : 'None failed'} />
        <Tile label="Typical answer time" value={duration(data.seconds.median)}
          detail={data.seconds.p90 !== null && `The slowest tenth took ${duration(data.seconds.p90)} or more`} />
        <Tile label="Tokens per answer" value={data.tokens.per_answer === null ? '–' : count(data.tokens.per_answer)}
          detail={`${count(data.tokens.in + data.tokens.out)} in all, in ${plural(data.model_calls, 'model call')}`} />
        <Tile label="Rate limits" value={count(data.waited.answers)}
          detail={[
            data.waited.answers ? `${plural(data.waited.answers, 'answer')} waited ${duration(data.waited.seconds)} in all` : 'No answer had to wait',
            data.fell_back ? `${plural(data.fell_back, 'answer')} came from the second model` : '',
          ].filter(Boolean).join('. ')} />
        <Tile label="Citations flagged" value={count(checks.flagged)}
          detail={checks.checked + checks.unchecked
            ? `of ${plural(checks.checked, 'checked answer')}${checks.unchecked ? `, ${count(checks.unchecked)} couldn't be checked` : ''}`
            : 'No answer was checked'} />
      </dl>

      {data.traced < data.answers && (
        <p className="detail">{plural(data.answers - data.traced, 'answer')} from before answers were timed {data.answers - data.traced === 1 ? 'counts' : 'count'} only as answers.</p>
      )}

      {data.steps.length > 0 && (
        <section className="usage-section" aria-labelledby="usage-steps">
          <h2 id="usage-steps">Where the time goes</h2>
          <Steps steps={data.steps} />
        </section>
      )}

      <section className="usage-section" aria-labelledby="usage-days">
        <h2 id="usage-days">By day</h2>
        {busyDays.length < data.by_day.length && <p className="detail">Only days with answers are listed.</p>}
        <table className="usage-table">
          <thead><tr><th scope="col">Day</th><th scope="col">Answers</th><th scope="col">Failed</th><th scope="col">Typical time</th><th scope="col">Tokens</th></tr></thead>
          <tbody>
            {busyDays.map((d) => (
              <tr key={d.date}>
                <th scope="row">{dayLabel(d.date)}</th>
                <td>{count(d.answers)}</td>
                <td className={d.failed ? 'failed' : undefined}>{count(d.failed)}</td>
                <td>{duration(d.median_seconds)}</td>
                <td>{count(d.tokens)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {data.models.length > 0 && (
        <section className="usage-section" aria-labelledby="usage-models">
          <h2 id="usage-models">Models</h2>
          <table className="usage-table">
            <thead><tr><th scope="col">Model</th><th scope="col">Calls</th><th scope="col">Failed</th><th scope="col">Tokens</th></tr></thead>
            <tbody>
              {data.models.map((m) => (
                <tr key={m.model}>
                  <th scope="row">{m.model}</th>
                  <td>{count(m.calls)}</td>
                  <td className={m.failed ? 'failed' : undefined}>{count(m.failed)}</td>
                  <td>{count(m.tokens)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {data.failures.length > 0 && (
        <section className="usage-section" aria-labelledby="usage-failures">
          <h2 id="usage-failures">Why answers failed</h2>
          <ul className="plain-list">
            {data.failures.map((f) => <li key={f.reason}>{f.reason} <span className="detail">({plural(f.count, 'time')})</span></li>)}
          </ul>
        </section>
      )}

    </>
  )
}

export function UsagePage() {
  const [stored, setDays] = useStored('ara.usage.days', '7')
  const days = PERIODS.includes(Number(stored)) ? Number(stored) : 7
  const { data, error, isPending, refetch } = useUsageSummary(days)
  const budget = data?.budget

  return (
    <div className="page">
      <header className="page-header">
        <h1>Usage</h1>
        <p className="page-count">Your answers in the last {days} days</p>
        <div className="segmented" role="group" aria-label="Period" style={{ '--at': PERIODS.indexOf(days), '--n': PERIODS.length } as CSSProperties}>
          {PERIODS.map((n) => <button key={n} type="button" aria-pressed={n === days} onClick={() => setDays(String(n))}>{n} days</button>)}
        </div>
      </header>
      <div className="page-body usage">
        {error && <Notice tone="error" action={<button className="button" onClick={() => refetch()}>Try again</button>}>{errorText(error)}</Notice>}
        {budget?.limit != null && (
          <Notice>You have asked {budget.asked} of your {budget.limit} questions today.</Notice>
        )}
        {isPending && <p className="detail working">Adding up your answers</p>}
        {data && (data.answers
          ? <Figures data={data} />
          : <p className="empty-line">No answers in the last {days} days. Ask a question in Chat and what it took shows up here.</p>)}
      </div>
    </div>
  )
}
