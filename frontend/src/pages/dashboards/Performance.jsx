import { useEffect, useState } from 'react'
import { api } from '../../api'
import { displayMarks } from './marks'

const labels = {
  assigned: 'Assigned', started: 'Started', active: 'Active', submitted: 'Submitted manually',
  expired: 'Time expired', unattempted: 'Not attempted', evaluated: 'Evaluated',
  passed: 'Provisional passes', failed: 'Provisional fails', average: 'Average score',
  highest: 'Highest score', lowest: 'Lowest score',
}
const statuses = {
  ACTIVE: 'Active', SUBMITTED: 'Submitted', EXPIRED: 'Time expired',
  NOT_STARTED: 'Not started', ABSENT: 'Absent',
}
const date = value => value ? new Date(value).toLocaleString() : '?'
const score = row => displayMarks(row.awarded) + ' / ' + displayMarks(row.maximum)

function Review({ data, close }) {
  const row = data.candidate
  return <>
    <div className="draft-bar">
      <h2>{row.name} ? {row.roll} ? {row.batch}</h2>
      <button onClick={close}>Back to performance</button>
    </div>
    <strong>{data.title} ? {data.subject}</strong>
    <p>{statuses[row.status]} ? {date(row.started_at)} ? {date(row.submitted_at)}</p>
    <div className="draft-note">
      <strong>{score(row)} ({row.percentage}%) ? Provisional {row.outcome.toLowerCase()}</strong>
      <p>{data.correct} correct ? {data.incorrect} incorrect ? {data.unanswered} unanswered</p>
      <small>Pass marks {displayMarks(data.pass_marks)} ? Evaluated {date(data.evaluated_at)} ? {data.policy}</small>
    </div>
    {data.questions.map((item, index) => <section key={index} className="answer-review">
      <strong>Question {index + 1} ? {item.verdict} ? {score(item)} marks</strong>
      <p>{item.text}</p>
      {['selected', 'correct'].map(key => <div key={key}>
        <b>{key === 'selected' ? 'Candidate answers' : 'Correct answers'}</b>
        {item[key].length ? <ul>{item[key].map(option => <li key={option}>{option}</li>)}</ul> : <p>Unanswered</p>}
      </div>)}
    </section>)}
  </>
}

export default function Performance({ exam }) {
  const [data, setData] = useState(null)
  const [review, setReview] = useState(null)
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [outcome, setOutcome] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const path = 'examinations/' + exam.id + '/performance/'
  useEffect(() => {
    const controller = new AbortController()
    api(path, { signal: controller.signal }).then(setData).catch(err => {
      if (!controller.signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [path])

  async function load(id) {
    setBusy(true)
    setError('')
    try {
      if (id) setReview(await api(path + id + '/'))
      else setData(await api(path))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const rows = data?.candidates.filter(row =>
    (!status || row.status === status) && (!outcome || row.outcome === outcome) &&
    [row.name, row.roll, row.batch].some(value => value.toLowerCase().includes(query.trim().toLowerCase())))

  if (review) return <Review data={review} close={() => setReview(null)} />
  return <div className="performance">
    <div className="draft-bar">
      <h2>Examination performance</h2>
      <button disabled={busy || (!data && !error)} onClick={() => load()}>Refresh performance</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p>Loading performance?</p>}
    {data && <>
      <div className="performance-stats">
        {Object.entries(labels).map(([key, label]) => <div key={key}>{label}
          <strong>{data.summary[key] == null ? '?' : displayMarks(data.summary[key])}</strong>
        </div>)}
      </div>
      <p>Scores include evaluated attempts only. Academic outcomes are provisional and private to the examiner.</p>
      <div className="performance-filters">
        <label>Find a candidate<input type="search" placeholder="Name, roll number or batch"
          value={query} onChange={e => setQuery(e.target.value)} /></label>
        <label>Attempt status<select value={status} onChange={e => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {Object.entries(statuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label>Academic outcome<select value={outcome} onChange={e => setOutcome(e.target.value)}>
          <option value="">All outcomes</option><option>Pass</option><option>Fail</option>
        </select></label>
      </div>
      {!rows.length ? <p>No matching candidates.</p> : <div className="performance-table">
        <table>
          <thead><tr>{['Candidate / roll', 'Batch', 'Status', 'Started', 'Submitted', 'Reason',
            'Score / max', 'Percentage', 'Provisional outcome', 'Review'].map(label => <th key={label}>{label}</th>)}</tr></thead>
          <tbody>{rows.map((row, index) => <tr key={row.attempt ?? 'new' + index}>
            <td><strong>{row.name}</strong><br />{row.roll}</td><td>{row.batch}</td>
            <td>{statuses[row.status]}</td><td>{date(row.started_at)}</td><td>{date(row.submitted_at)}</td>
            <td>{row.reason === 'MANUAL' ? 'Manual' : row.reason === 'TIME_EXPIRED' ? 'Time expired' : '?'}</td>
            <td>{row.outcome ? score(row) : '?'}</td><td>{row.outcome ? row.percentage + '%' : '?'}</td>
            <td>{row.outcome || (row.submitted_at ? 'Evaluation pending' : '?')}</td>
            <td>{row.outcome && <button disabled={busy} onClick={() => load(row.attempt)}>Review</button>}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    </>}
  </div>
}
