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
    <p className="draft-note">Examination taking is not yet available. Times shown in {Intl.DateTimeFormat().resolvedOptions().timeZone}.</p>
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
  return <Dashboard {...props} title="Candidate" sections={sections}
    workspaces={{ Examinations: AssignedExams }} profile={<MyAcademics candidate />}
    checklist="Before your exam"
    tasks={['Charge your laptop', 'Check your internet connection', 'Find a quiet, well-lit space', 'Close unrelated tabs']} />;
}
