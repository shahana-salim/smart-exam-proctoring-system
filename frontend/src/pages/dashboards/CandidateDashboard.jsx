import Taking from './Taking'
import Dashboard from './Dashboard';
import MyAcademics from './MyAcademics';

import { useEffect, useState } from 'react'
import { api } from '../../api'
import { displayMarks } from './marks'
import './Examinations.css'

const groups = [
  ['SCHEDULED', 'Upcoming Examinations', 'Scheduled'],
  ['ONGOING', 'Available Examinations', 'Ongoing'],
  ['COMPLETED', 'Completed Examinations', 'Completed'],
]

function ExamAction({ row }) {
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const href = '#exam-' + row.id
  if (['SUBMITTED', 'EXPIRED'].includes(row.attempt_status)) return <div>
    <strong>{row.attempt_status === 'SUBMITTED' ? 'Submitted' : 'Time Expired'}</strong>
    <small>Results are awaiting examiner review and publication.</small>
  </div>
  if (row.attempt_status === 'ACTIVE') return <a href={href}>Resume Examination</a>
  if (row.status !== 'ONGOING') return <span>Not Attempted</span>

  async function start() {
    setBusy(true)
    try {
      await api('assigned-examinations/' + row.id + '/attempt/', { method: 'POST', data: { confirm: true } })
      location.hash = href
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }
  if (!confirm) return <button onClick={() => setConfirm(true)}>Start Examination</button>
  return <div className="exam-rules">
    <strong>{row.question_count} questions &middot; One attempt</strong>
    <p>The timer keeps running if you leave. The scheduled end may shorten your time.
      Only saved answers count, including those marked for review.</p>
    <p>{row.auto_submit ? 'Saved answers submit automatically at expiry.' :
      'Submit manually before time runs out. At expiry your attempt closes with saved answers only.'}</p>
    {error && <p role="alert">{error}</p>}
    {row.webcam_monitoring ? <>
      <p>Webcam required. Face count and head position are checked locally.
        Only event details are shared. No audio or video is recorded.</p>
      <a href={href}>Check webcam</a>
    </> : <button disabled={busy} onClick={start}>Confirm start</button>}
    <button disabled={busy} onClick={() => setConfirm(false)}>Cancel</button>
  </div>
}

function AssignedExams() {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const data = await api('assigned-examinations/', { signal: controller.signal })
        setRows(data)
        setError('')
      } catch (err) {
        if (!controller.signal.aborted) setError(err.message)
      }
    }
    refresh()
    const timer = setInterval(refresh, 30000)
    return () => { controller.abort(); clearInterval(timer) }
  }, [])

  return <section className="drafts">
    <p className="draft-note">Times shown in {Intl.DateTimeFormat().resolvedOptions().timeZone}.</p>
    {error && <p role="alert">{error}</p>}
    {!rows && !error && <p>Loading examinations...</p>}
    {rows && groups.map(([status, heading, label]) => {
      const exams = rows.filter(row => row.status === status)
      return <section key={status}>
        <h2>{heading} ({exams.length})</h2>
        {!exams.length && <p>No examinations in this section.</p>}
        {exams.map(row => <article key={row.id}>
          <div>
            <strong>{row.title}</strong>
            <p>{row.subject} &middot; {row.examiner}</p>
            <p>{new Date(row.start_time).toLocaleString()} &ndash; {new Date(row.end_time).toLocaleString()}</p>
            <p>{row.duration_minutes} minutes &middot; {displayMarks(row.total_marks)} marks</p>
            <p className="instructions">Instructions &middot; {row.instructions || 'None provided'}</p>
          </div>
          <span className="draft-tag">{label}</span>
          <ExamAction row={row} />
        </article>)}
      </section>
    })}
  </section>
}

const sections = [
  ['calendar', 'Examinations'],
  ['chart', 'My results', 'Results are not available yet.', 'Published scores will appear here once result reporting is connected.'],
];

export default function CandidateDashboard(props) {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const change = () => setHash(location.hash)
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  const match = hash.match(/^#exam-(\d+)$/)
  if (match) return <Taking key={hash} exam={match[1]} />
  return <Dashboard {...props} title="Candidate" sections={sections}
    workspaces={{ Examinations: AssignedExams }} profile={<MyAcademics candidate />}
    checklist="Before your exam"
    tasks={['Charge your laptop', 'Check your internet connection', 'Find a quiet, well-lit space', 'Close unrelated tabs']} />;
}
