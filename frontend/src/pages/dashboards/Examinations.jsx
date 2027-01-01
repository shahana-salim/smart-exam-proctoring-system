import Performance from './Performance'
import MarksInput from './MarksInput'
import { displayMarks, marksHint, validMarks } from './marks'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api'
import './Examinations.css'
import Questions from './Questions'
import CandidateAssignment, { AcademicSelection } from './CandidateAssignment'

const labels = { DRAFT: 'Draft', SCHEDULED: 'Scheduled', ONGOING: 'Ongoing', COMPLETED: 'Completed' }
const path = 'examinations/'
const settings = {
  randomize_questions: 'Question randomization',
  randomize_options: 'Option randomization',
  auto_submit: 'Automatic submission',
  webcam_monitoring: 'Webcam monitoring (configuration only)',
  browser_monitoring: 'Browser monitoring (configuration only)',
}
const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
const formatDate = value => new Date(value).toLocaleString(undefined, {
  dateStyle: 'medium', timeStyle: 'short',
})

function localInput(value) {
  if (!value) return ''
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

function DraftForm({ exam, save, cancel, busy, error }) {
  const [warning, setWarning] = useState('')
  const [target, change] = useState(null)
  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    if (!validMarks(data.pass_marks)) return setWarning(marksHint)
    const start = new Date(data.start_time)
    const end = new Date(data.end_time)
    if (start <= new Date() && data.start_time !== localInput(exam.start_time)) return setWarning('Choose a future start time.')
    if (end <= start) return setWarning('End time must be after start time.')
    if (end - start < Number(data.duration_minutes) * 60000) {
      return setWarning('Duration cannot exceed the examination window.')
    }
    if (!data.title.trim()) return setWarning('Enter a title.')
    setWarning('')
    data.start_time = data.start_time === localInput(exam.start_time) ? exam.start_time : start.toISOString()
    data.end_time = data.end_time === localInput(exam.end_time) ? exam.end_time : end.toISOString()
    if (target) data.target = target
    for (const key of Object.keys(settings)) data[key] = key in data
    save(data)
  }

  return <form onSubmit={submit}>
    <h2>{exam.id ? 'Edit draft' : 'New examination'}</h2>
    <fieldset disabled={busy}>
      <legend>Examination details</legend>
      <div className="draft-grid">
        <label>Examination title<input name="title" required maxLength={200} defaultValue={exam.title} /></label>
      </div>
      <label>Description<textarea name="description" rows={2} defaultValue={exam.description} /></label>
      <label>Candidate instructions<textarea name="instructions" rows={3} defaultValue={exam.instructions} /></label>
    </fieldset>
    <AcademicSelection {...{ exam, target, change }} />
    <fieldset disabled={busy}>
      <legend>Proposed examination window</legend>
      <p>Times are shown in {zone}. Saving a draft does not schedule it.</p>
      <div className="draft-grid">
        <label>Start date and time<input type="datetime-local" name="start_time" required defaultValue={localInput(exam.start_time)} /></label>
        <label>End date and time<input type="datetime-local" name="end_time" required defaultValue={localInput(exam.end_time)} /></label>
        <label>Duration (minutes)<input type="number" name="duration_minutes" min="1" required defaultValue={exam.duration_minutes} /></label>
        <MarksInput label="Pass marks" name="pass_marks" initial={exam.pass_marks} />
      </div>
    </fieldset>
    <fieldset disabled={busy}>
      <legend>Configuration preferences</legend>
      <p>Randomization applies when an attempt starts. Turning off automatic submission adds a manual submission reminder. The deadline always closes the attempt. Monitoring is inactive.</p>
      <div className="draft-grid">
        {Object.entries(settings).map(([key, label]) =>
          <label className="preference" key={key}>
            <input name={key} type="checkbox" defaultChecked={exam[key]} />{label}
          </label>)}
      </div>
    </fieldset>
    {(warning || error) && <p role="alert">{warning || error}</p>}
    <div className="draft-bar">
      <button className="save" disabled={busy}>{busy ? 'Saving...' : 'Save draft'}</button>
      <button type="button" onClick={cancel} disabled={busy}>Cancel</button>
    </div>
  </form>
}

function Summary({ exam }) {
  const selected = Object.entries(settings).filter(([key]) => exam[key]).map(([, label]) => label)
  return <>
    <span className="draft-tag">{labels[exam.status]}</span>
    <h2>{exam.title}</h2>
    <dl>
      <dt>Academic subject</dt><dd>{exam.academic_subject ? exam.subject : 'Not linked'}</dd>
      {exam.original_subject && <><dt>Original subject</dt><dd>{exam.original_subject}</dd></>}
      <dt>Selected batches</dt><dd>{exam.batches.map(row => row.name).join(', ') || 'None selected'}</dd>
      <dt>Assigned candidates</dt><dd>{exam.assigned_count}</dd>
      <dt>Description</dt><dd>{exam.description || 'No description'}</dd>
      <dt>Candidate instructions</dt><dd>{exam.instructions || 'No instructions'}</dd>
      <dt>Availability ({zone})</dt>
      <dd>{formatDate(exam.start_time)} &ndash; {formatDate(exam.end_time)}</dd>
      <dt>Duration</dt><dd>{exam.duration_minutes} minutes</dd>
      <dt>Question count</dt><dd>{exam.question_count}</dd>
      <dt>Total marks</dt><dd>{displayMarks(exam.total_marks)}</dd>
      <dt>Pass marks</dt><dd>{displayMarks(exam.pass_marks)}
        {!validMarks(exam.pass_marks) && <span className="invalid-mark"> &middot; Edit draft to correct pass marks</span>}
      </dd>
      <dt>Configuration preferences</dt><dd>{selected.join(', ') || 'None selected'}</dd>
    </dl>
  </>
}

export default function Examinations({ overview, institution, onManage }) {
  const [list, setList] = useState(null)
  const [exam, setExam] = useState(null)
  const [editing, setEditing] = useState(false)
  const [questions, setQuestions] = useState(false)
  const [filter, setFilter] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api(path, { signal: controller.signal }).then(setList).catch(err => {
      if (!controller.signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [retry])

  // Refresh server-derived states without overwriting an open draft or confirmation.
  useEffect(() => {
    if (busy || (exam && exam.status !== 'SCHEDULED' && exam.status !== 'ONGOING')) return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      if (!exam) {
        setRetry(value => value + 1)
        return
      }
      api(path + exam.id + '/', { signal: controller.signal }).then(updated => {
        setExam(updated)
        setList(items => items.map(row => row.id === updated.id ? updated : row))
      }).catch(err => {
        if (!controller.signal.aborted) setError(err.message)
      })
    }, 30000)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [exam, busy, retry])

  function show(item, edit = false) {
    setConfirming(false)
    setExam(item)
    setEditing(edit)
    setNotice('')
    setError('')
    window.scrollTo(0, 0)
  }

  async function request(method, item, data, action = '') {
    setError('')
    setNotice('')
    setBusy(true)
    try {
      if (item.id && data?.target) {
        const { rows } = await api(path + item.id + '/candidates/')
        const affected = rows.filter(row => row.assignment && !data.target.allocations.includes(row.allocation))
        if (affected.length) {
          const names = affected.slice(0, 10).map(row => row.name + ' · ' + row.roll + ' · ' + row.batch)
          if (affected.length > 10) names.push('And ' + (affected.length - 10) + ' more')
          if (!window.confirm('Saving will remove ' + affected.length + ' incompatible assignment(s):\n' +
            names.join('\n') + '\nContinue?')) return
          data.target = { ...data.target, confirm_removals: affected.map(row => row.assignment) }
        }
      }
      const result = await api(item.id ? path + item.id + '/' + action : path, { method, data })
      if (method === 'GET') return show(result)
      const remaining = list.filter(entry => entry.id !== item.id)
      setList(result ? [result, ...remaining] : remaining)
      setQuery('')
      show(result)
      setFilter('')
      setNotice(action ? (result.status === 'DRAFT' ? 'Returned to draft.' : 'Examination published.') : result ? 'Draft saved.' : 'Draft deleted.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const refreshExam = useCallback(updated => {
    setExam(updated)
    setList(items => [updated, ...items.filter(item => item.id !== updated.id)])
  }, [])

  if (questions) return <Questions exam={exam} onRefresh={refreshExam} onBack={() => {
    setQuestions(false)
    window.scrollTo(0, 0)
  }} />

  const draft = exam?.status === 'DRAFT'
  const matches = list?.filter(item => (!filter || item.status === filter) && (item.title + ' ' + item.subject)
    .toLowerCase().includes(query.trim().toLowerCase()))

  return <section className="drafts">
    <small>{institution}</small>
    {notice && <p role="status">{notice}</p>}
    {error && !editing && <p role="alert">{error}</p>}
    {!list && (error ? <button onClick={() => { setError(''); setRetry(retry + 1) }}>Retry</button>
      : <p>Loading examinations...</p>)}
    {list && !exam && <>
      <div className="draft-bar">
        <h2>My examinations ({list.length})</h2>
        <button className="save" onClick={overview ? onManage : () => show({}, true)}>
          {overview ? 'Manage examinations' : 'New examination'}
        </button>
      </div>
      {!overview && <label>Filter by status
        <select value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="">All statuses</option>
          {Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>}
      {!overview && list.length > 0 && <input type="search" placeholder="Search by title or subject"
        aria-label="Search examinations" value={query} onChange={e => setQuery(e.target.value)} />}
      {!matches.length && <p className="draft-empty">{list.length ? 'No matching examinations.' :
        'No drafts yet. Start with an examination title and proposed dates.'}</p>}
      {matches.slice(0, overview ? 3 : undefined).map(item => <article key={item.id}>
        <div>
          <strong>{item.title}</strong>
          <p>{item.subject || 'Subject not linked'} &middot; {item.duration_minutes} min</p>
          <small>{formatDate(item.start_time)} &middot; {zone}</small>
        </div>
        <small>{item.assigned_count} assigned {item.readiness && (item.readiness.ready ? ' / Ready to publish' : ' / Needs attention')}</small>
        <span className="draft-tag">{labels[item.status]}</span>
        {!overview &&
          <button disabled={busy} onClick={() => request('GET', item)}>View details &rarr;</button>}
      </article>)}
    </>}
    {exam && (editing ?
      <DraftForm exam={exam} busy={busy} error={error} cancel={() => show(exam.id ? exam : null)}
        save={data => request(exam.id ? 'PUT' : 'POST', exam, data)} /> :
      <>
        {confirming && <h2>Confirm publication</h2>}
        <Summary exam={exam} />
        {confirming ? <>
          <p>Publishing locks these details and shows the examination to assigned candidates.</p>
          <div className="draft-bar">
            <button className="save" disabled={busy} onClick={() =>
              request('POST', exam, { updated_at: exam.updated_at }, 'publish/')}>Confirm publication</button>
            <button disabled={busy} onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </> : <>
        {draft ? <section className="readiness">
          <h3>Publishing readiness</h3>
          {exam.readiness.checks.map(row => <p key={row.label} className={row.passed ? 'pass' : 'issue'}>
            <strong>{row.passed ? 'Passed' : 'Incomplete'} &middot; {row.label}</strong> {row.message}
          </p>)}
          <button className="save" disabled={busy || !exam.readiness.ready} onClick={() => {
            setConfirming(true)
            window.scrollTo(0, 0)
          }}>Publish Examination</button>
          <button disabled={busy} onClick={() => request('GET', exam)}>Refresh checks</button>
        </section> : <p>Published {formatDate(exam.published_at)} &middot; Editing locked</p>}
        <div className="draft-bar">
          <button disabled={busy} onClick={() => show(null)}>All examinations</button>
          {exam.can_unpublish && <button disabled={busy} onClick={() => {
            if (window.confirm('Hide this examination from candidates and return it to draft?'))
              request('POST', exam, { updated_at: exam.updated_at }, 'unpublish/')
          }}>Unpublish</button>}
        </div>
        {!draft && <Performance key={exam.id} exam={exam} />}
        {draft && <>
        <div className="draft-bar">
          <button disabled={busy} className="save" onClick={() => {
            setNotice('')
            setQuestions(true)
            window.scrollTo(0, 0)
          }}>Manage questions</button>
          <button disabled={busy} onClick={() => show(exam, true)}>Edit draft</button>

          <button disabled={busy} className="remove" onClick={() => {
            if (window.confirm('Permanently delete the draft "' + exam.title + '"?')) request('DELETE', exam)
          }}>Delete draft</button>
        </div>
        <CandidateAssignment key={exam.id} exam={exam} onRefresh={refreshExam} />
        </>}
        </>}
      </>)}

  </section>
}
