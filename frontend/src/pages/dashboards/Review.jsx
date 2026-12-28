import { useState } from 'react'
import { api } from '../../api'
import { kinds, levels } from './questionTypes'
import { displayMarks } from './marks'
import QuestionEditor from './QuestionEditor'
import './Review.css'

const states = { PENDING: 'Pending', APPROVED: 'Approved', REJECTED: 'Rejected' }
const origins = { ORIGINAL: 'Original AI draft', EDITED: 'Examiner edited', REGENERATED: 'AI regenerated' }
const pageSize = 5

function Content({ q }) {
  return <>
    <div className="review-row">
      <span className={'review-status ' + q.review_status}>{states[q.review_status]}</span>
      <small>Version {q.revision} &middot; {origins[q.origin]} &middot; {q.topic}</small>
    </div>
    <small>{kinds[q.kind]} &middot; {levels[q.difficulty]} &middot; {displayMarks(q.marks)} marks</small>
    <h3>{q.text}</h3>
    <ol type="A">{q.options.map((option, index) => <li key={index}>
      {option} {q.correct_answers.includes(index) && <span className="draft-tag">Correct</span>}
    </li>)}</ol>
    <p className="explanation">{q.explanation}</p>
    {q.origin === 'EDITED' && <p className="marks-note">These references belong to the AI version. Check the edited question and answer against the PDF yourself.</p>}
    {q.references.map((ref, index) => <blockquote key={index}>
      <strong>PDF page {ref.page}</strong>{ref.quote}
    </blockquote>)}
    {q.revision_metadata?.feedback && <p>Regeneration feedback: {q.revision_metadata.feedback}</p>}
  </>
}

function Versions({ path, id }) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  async function load(event) {
    if (!event.currentTarget.open || rows) return
    setError('')
    try {
      setRows(await api(path + 'questions/' + id + '/versions/'))
    } catch (err) {
      setError(err.message)
    }
  }
  return <details className="previous" onToggle={load}>
    <summary>Previous versions</summary>
    {error ? <p role="alert">{error}</p> : !rows ? <p>Loading versions...</p> :
      rows.map(q => <div key={q.revision}><Content q={q} /></div>)}
  </details>
}

function Regenerate({ submit, cancel, busy }) {
  const [consent, setConsent] = useState(false)
  return <form className="sharing" onSubmit={event => {
    event.preventDefault()
    submit({ feedback: event.currentTarget.elements.feedback.value, consent })
  }}>
    <label>Examiner feedback (optional)
      <textarea name="feedback" rows={2} maxLength={500} placeholder="For example, avoid ambiguous options" />
    </label>
    <p>Google Gemini will receive excerpts from the cited PDF pages, question stems from this set, question settings and your feedback. Free-tier data may be used to improve Google products. Exclude confidential and personal details.</p>
    <p>The current version stays available until a replacement passes validation. The new version will need approval.</p>
    <label className="preference">
      <input type="checkbox" checked={consent} disabled={busy} onChange={e => setConsent(e.target.checked)} />
      I authorize sharing these inputs with Google Gemini.
    </label>
    <div className="review-row">
      <button className="save" disabled={!consent || busy}>Regenerate question</button>
      <button type="button" disabled={busy} onClick={cancel}>Cancel</button>
    </div>
  </form>
}

function Actions({ rows, target, busy, act, bulk = false }) {
  const approved = rows.length > 0 && rows.every(row => row.review_status === 'APPROVED')
  const inBank = rows.some(row => row.bank_id)
  const inExam = rows.some(row => row.exam_ids.includes(target))
  const single = !bulk && rows[0]
  return <>
    <button disabled={busy || !rows.length || approved} onClick={() => act('approve', rows)}>
      {bulk ? 'Approve selected' : 'Approve'}
    </button>
    <button disabled={busy || !rows.length || rows.every(row => row.review_status === 'REJECTED')}
      onClick={() => act('reject', rows)}>{bulk ? 'Reject selected' : 'Reject'}</button>
    <button disabled={busy || !approved || inBank} onClick={() => act('bank', rows)}>
      {single && inBank ? 'Saved to bank' : bulk ? 'Save selected to bank' : 'Save to bank'}
    </button>
    <button disabled={busy || !approved || !target || inExam} onClick={() => act('exam', rows)}>
      {single && inExam ? 'Already in draft' : bulk ? 'Add selected to draft' : 'Add to draft'}
    </button>
  </>
}

export default function Review({ run, exams, update, busy, setBusy }) {
  const [filter, setFilter] = useState('ALL')
  const [page, setPage] = useState(0)
  const [ids, setIds] = useState([])
  const [target, setTarget] = useState(0)
  const [panel, setPanel] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [working, setWorking] = useState(null)
  const path = 'generation-runs/' + run.id + '/'
  const all = run.drafts
  const filtered = all.filter(q => filter === 'ALL' || q.review_status === filter)
  const pageCount = Math.ceil(filtered.length / pageSize)
  const current = Math.min(page, Math.max(0, pageCount - 1))
  const visible = filtered.slice(current * pageSize, (current + 1) * pageSize)
  const selection = all.filter(row => ids.includes(row.id))
  const destination = exams.find(exam => exam.id === target)

  function open(next) {
    setMessage('')
    setError('')
    setPanel(next)
  }

  async function act(operation, rows, options = {}) {
    const count = rows.length
    const noun = count === 1 ? 'question' : 'questions'
    const title = destination?.title
    const prompts = {
      approve: 'Approve', reject: 'Reject', bank: 'Copy to your question bank',
      exam: 'Copy to "' + title + '"',
    }
    if (prompts[operation] && !window.confirm(prompts[operation] + ' (' + count + ' ' + noun + ')?')) return
    if (operation === 'edit' && rows[0].review_status === 'APPROVED' &&
        !window.confirm('Save as a new pending version? Existing copies will be unchanged.')) return
    setWorking(rows[0].id)
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await api(path + 'review/', {
        method: 'POST', data: {
          operation, ...options, exam_id: operation === 'exam' ? target : undefined,
          selection: rows.map(({ id, revision, review_status }) => ({ id, revision, review_status })),
        },
      })
      update(result.run)
      setPanel(null)
      setIds([])
      const summary = result.exam
      const messages = {
        approve: count + ' ' + noun + ' approved.',
        reject: count + ' ' + noun + ' rejected.',
        bank: count + ' ' + noun + ' copied to your question bank.',
        edit: 'Edits saved. This version needs approval.',
        regenerate: 'Replacement saved for review. The previous version is in history.',
      }
      setMessage(summary ? title + ' now has ' + summary.question_count + ' questions and ' +
        displayMarks(summary.total_marks) + ' total marks.' : messages[operation])
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
      setWorking(null)
    }
  }

  return <div className="review">
    <div className="review-row review-counts">
      {Object.entries({ ALL: 'Total', ...states }).map(([key, label]) =>
        <button key={key} aria-pressed={filter === key} disabled={busy || !!panel}
          onClick={() => { setFilter(key); setPage(0); setIds([]); open(null) }}>
          {label} {key === 'ALL' ? all.length : all.filter(q => q.review_status === key).length}
        </button>)}
    </div>
    <label>Destination examination
      <select value={target} disabled={busy || !exams.length} onChange={e => setTarget(Number(e.target.value))}>
        <option value={0}>{exams.length ? 'Choose your draft to enable adding questions' : 'No examination drafts available'}</option>
        {exams.map(exam => <option key={exam.id} value={exam.id}>{exam.title} &middot; {exam.subject} (#{exam.id})</option>)}
      </select>
    </label>
    {visible.length > 0 && !panel && <div className="review-tools">
      <div className="review-row">
        <button disabled={busy} onClick={() => setIds([...new Set([...ids, ...visible.map(q => q.id)])])}>Select page</button>
        <button disabled={busy} onClick={() => setIds(filtered.map(q => q.id))}>Select all filtered</button>
        <button disabled={busy || !ids.length} onClick={() => setIds([])}>Clear selection</button>
        <strong>{selection.length} selected</strong>
      </div>
      {!!selection.length && <div className="review-row">
        <Actions bulk rows={selection} target={target} busy={busy} act={act} />
      </div>}
      {selection.length > 0 && <small>Copies require approved questions that are all new to the destination.</small>}
    </div>}
    {error && !panel && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    {!visible.length && <p className="draft-empty">No questions match this status.</p>}
    {visible.map(q => <article className="question-card" key={q.id}>
      <label className="preference">
        <input type="checkbox" disabled={busy || !!panel} checked={ids.includes(q.id)}
          onChange={event => setIds(event.target.checked ? [...ids, q.id] : ids.filter(id => id !== q.id))} />
        Question {all.indexOf(q) + 1}
      </label>
      <Content q={q} />
      {q.revision > 1 && <Versions path={path} id={q.id} key={q.revision} />}
      {q.bank_id && <small>Bank copy saved. Subsequent revisions do not change it.</small>}
      <div className="review-row">
        <button disabled={busy || !!panel} onClick={() => open({ id: q.id, type: 'edit' })}>Edit</button>
        <button disabled={busy || !!panel} onClick={() => open({ id: q.id, type: 'regenerate' })}>Regenerate</button>
        <Actions rows={[q]} target={target} busy={busy || !!panel} act={act} />
      </div>
      {working === q.id && <p role="status">Processing request...</p>}
      {panel?.id === q.id && (panel.type === 'edit' ?
        <QuestionEditor item={q} review busy={busy} error={error} onCancel={() => open(null)}
          onSave={changes => act('edit', [q], { changes })} /> :
        <>
          <Regenerate busy={busy} cancel={() => open(null)} submit={options => act('regenerate', [q], options)} />
          {error && <p role="alert">{error}</p>}
        </>)}
    </article>)}
    {pageCount > 1 && <div className="review-row">
      <button disabled={busy || !!panel || !current} onClick={() => setPage(current - 1)}>Previous questions</button>
      <span>Page {current + 1} of {pageCount}</span>
      <button disabled={busy || !!panel || current + 1 === pageCount} onClick={() => setPage(current + 1)}>Next questions</button>
    </div>}
  </div>
}
