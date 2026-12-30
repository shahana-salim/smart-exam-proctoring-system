import { useEffect, useState } from 'react'
import { api } from '../../api'
import { kinds, levels } from './questionTypes'
import Review from './Review'
import { displayMarks } from './marks'

function Run({ run, latest, ...reviewProps }) {
  const preferences = run.preferences
  return <details className="generation-run" open={latest}>
    <summary>
      {new Date(run.created_at).toLocaleString()} &middot; {run.drafts.length} drafts
      &middot; {run.status === 'FAILED' ? 'Failed' : 'Review questions'}
    </summary>
    <p>{preferences.subject} &middot; {preferences.topic || 'All topics'} &middot; {run.model_name}</p>
    <small>{preferences.question_count} requested &middot; {kinds[preferences.kind] || 'Mixed types'}
      {' '}&middot; {levels[preferences.difficulty] || 'Mixed difficulty'} &middot; {displayMarks(preferences.marks_per_question)} marks each</small>
    {run.error && <p role="alert">{run.error}</p>}
    {run.status === 'COMPLETE' && <Review run={run} {...reviewProps} />}
  </details>
}

export default function GenerationPanel({ material, dirty, busy, setBusy }) {
  const [exams, setExams] = useState([])
  const [runs, setRuns] = useState(null)
  const [error, setError] = useState('')
  const [consent, setConsent] = useState(false)
  const [sending, setSending] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const path = 'study-materials/' + material.id + '/generations/'
  const running = runs?.find(run => run.status === 'RUNNING')
  const processing = sending || Boolean(running)

  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function load() {
      try {
        const history = await api(path, { signal: controller.signal })
        if (controller.signal.aborted) return
        setRuns(history)
        if (sending || history.some(run => run.status === 'RUNNING')) {
          timer = setTimeout(load, 2500)
        }
      } catch (err) {
        if (!controller.signal.aborted) setError(err.message)
      }
    }
    load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [path, sending, refresh])

  useEffect(() => {
    const controller = new AbortController()
    api('examinations/', { signal: controller.signal }).then(rows => setExams(rows.filter(row => row.status === 'DRAFT'))).catch(err => {
      if (!controller.signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [refresh])

  async function start() {
    if (!consent || dirty || busy || processing) return
    setBusy(true)
    setSending(true)
    setError('')
    setConsent(false)
    try {
      await api(path, { method: 'POST', data: { consent: true } })
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
      setBusy(false)
    }
  }

  return <section className="generation questions">
    <h2>Generate question drafts</h2>
    <p>{material.filename} &middot; {material.question_count} questions
      {' '}&middot; {displayMarks(material.marks_per_question)} marks each</p>
    {(dirty || !material.subject) && <p className="marks-note">Save your preferences before generating.</p>}
    <div className="sharing">
      <strong>Before sharing with Google Gemini</strong>
      <p>Generation sends extracted PDF excerpts and saved preferences to Google. Free-tier data may be used to improve Google products. Only submit material you are authorized to share. Exclude confidential and personal information.</p>
      <label className="preference">
        <input type="checkbox" checked={consent} disabled={busy || processing || dirty || !material.subject}
          onChange={event => setConsent(event.target.checked)} />
        I authorize sending this content to Google Gemini.
      </label>
    </div>
    <button className="save" disabled={!runs || !consent || busy || processing || dirty || !material.subject}
      onClick={start}>{processing ? 'Generating...' : 'Generate Questions'}</button>
    {processing && <div role="status">
      <p>{running ? running.progress + ' of ' + running.preferences.question_count + ' questions validated' :
        'Preparing PDF excerpts and requesting structured questions...'}</p>
      <progress value={running?.progress} max={running?.preferences.question_count || material.question_count} />
    </div>}
    {error && <p role="alert">{error}</p>}
    <div className="draft-bar">
      <h2>Generation history</h2>
      <button disabled={busy || sending} onClick={() => { setError(''); setRefresh(v => v + 1) }}>Refresh history</button>
    </div>
    <p>Check each answer and citation against the PDF. Only approved versions can be copied. Later edits do not update existing copies.</p>
    {runs?.length === 0 && !sending && <p>No requests for this PDF yet.</p>}
    {runs?.filter(run => run.status !== 'RUNNING').map((run, index) =>
      <Run key={run.id} run={run} latest={index === 0} exams={exams} busy={busy || processing}
        setBusy={setBusy} update={changed => setRuns(rows => rows.map(row => row.id === changed.id ? changed : row))} />)}
  </section>
}
