import Editor from './QuestionEditor'
import QuestionBank from './QuestionBank'
import { kinds, levels } from './questionTypes'
import { displayMarks, validMarks } from './marks'
import { useEffect, useState } from 'react'
import { api } from '../../api'
import './Questions.css'

function Preview({ items }) {
  return <>
    <h2>Candidate preview</h2>
    <p>Try selecting answers. Selections are temporary and are never submitted.</p>
    {items.map(q => <fieldset key={q.id}>
      <legend>Question {q.position} &middot; {displayMarks(q.marks)} marks</legend>
      <h3>{q.text}</h3>
      {q.kind === 'MULTIPLE' && <p>Select all that apply.</p>}
      {q.options.map(option => <label className="choice" key={option}>
        <input type={q.kind === 'MULTIPLE' ? 'checkbox' : 'radio'} name={'preview-' + q.id} />
        <span>{option}</span>
      </label>)}
    </fieldset>)}
  </>
}

export default function Questions({ exam, onBack, onRefresh }) {
  const [items, setItems] = useState(null)
  const [importing, setImporting] = useState(false)
  const [saving, setSaving] = useState(null)
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState(false)
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const path = 'examinations/' + exam.id + '/'
  const questions = path + 'questions/'

  function changeMode(next) {
    setNotice('')
    setError('')
    setItems(null)
    setPreview(next)
    setRevision(v => v + 1)
  }

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    Promise.all([api(questions + (preview ? 'preview/' : ''), { signal }), api(path, { signal })])
      .then(([rows, details]) => {
        if (signal.aborted) return
        setItems(rows)
        onRefresh(details)
      })
      .catch(err => { if (!signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [path, questions, preview, revision, onRefresh])

  function edit(item) {
    setEditing(item)
    setNotice('')
    setError('')
    window.scrollTo(0, 0)
  }

  async function mutate(suffix, method, data) {
    setBusy(true)
    setNotice('')
    setError('')
    try {
      await api(questions + suffix, { method, data })
      if (editing) edit(null)
      changeMode(false)
      if (saving) {
        setSaving(null)
        setNotice('Question saved to your bank.')
      }
      if (importing) {
        setImporting(false)
        setNotice('Imported ' + data.ids.length + ' question(s) into this draft.')
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function move(index, offset) {
    const ids = items.map(item => item.id)
    ids.splice(index + offset, 0, ids.splice(index, 1)[0])
    mutate('reorder/', 'PUT', { ids })
  }

  if (importing) return <QuestionBank institution={exam.title} existing={items.map(q => q.bank_question)}
    origins={items.map(q => q.origin_draft_id)}
    busy={busy} failure={error} onCancel={() => { setImporting(false); setError('') }}
    onImport={ids => mutate('import/', 'POST', { ids })} />

  if (saving) return <section className="drafts questions">
    <h2>Save to question bank</h2>
    <p>{saving.text}</p>
    <form onSubmit={event => {
      event.preventDefault()
      mutate(saving.id + '/save-to-bank/', 'POST', Object.fromEntries(new FormData(event.currentTarget)))
    }}>
      <label>Subject<input required name="subject" maxLength={160} defaultValue={exam.subject} /></label>
      <label>Topic<input required name="topic" maxLength={160} /></label>
      {error && <p role="alert">{error}</p>}
      <div className="draft-bar">
        <button className="save" disabled={busy}>Save to bank</button>
        <button type="button" disabled={busy} onClick={() => { setSaving(null); setError('') }}>Cancel</button>
      </div>
    </form>
  </section>

  return <section className="drafts questions">
    {notice && <p role="status">{notice}</p>}
    <small>{exam.subject}</small>
    <h2>{exam.title}</h2>
    {!preview && <div className="question-stats">
      <span>Questions <b>{exam.question_count}</b></span>
      <span>Total marks <b>{displayMarks(exam.total_marks)}</b></span>
      <span>Pass marks <b>{displayMarks(exam.pass_marks)}</b></span>
    </div>}
    {!preview && Number(exam.total_marks) < Number(exam.pass_marks) &&
      <p className="marks-note">Total marks are below the pass mark. You can keep adding questions to this draft.</p>}
    {editing ? <Editor item={editing} busy={busy} error={error} onCancel={() => edit(null)}
      onSave={data => mutate(editing.id ? editing.id + '/' : '', editing.id ? 'PUT' : 'POST', data)} /> :
      <>
        <div className="draft-bar">
          <button disabled={busy} onClick={onBack}>&larr; Draft details</button>
          {preview ? <button onClick={() => changeMode(false)}>Exit preview</button> : <>
            <button disabled={busy || !items?.length} onClick={() => changeMode(true)}>Candidate preview</button>
            <button disabled={busy || !items} onClick={() => { setError(''); setImporting(true) }}>Import from bank</button>
            <button className="save" disabled={busy || !items} onClick={() => edit({})}>Add question</button>
          </>}
        </div>
        {error && <p role="alert">{error}</p>}
        {!items && (error ? <button onClick={() => changeMode(preview)}>Retry</button> : <p>Loading questions...</p>)}
        {items && (preview ? <Preview items={items} /> : <>
          {!items.length && <p className="draft-empty">Add your first question to begin building this examination.</p>}
          {items.map((q, i) => <article className="question-card" key={q.id}>
            <small>Q{q.position} &middot; {kinds[q.kind]} &middot; {levels[q.difficulty]} &middot; {displayMarks(q.marks)} marks</small>
            {!validMarks(q.marks) && <p className="invalid-mark">Edit this question to correct its marks.</p>}
            <h3>{q.text}</h3>
            <ol type="A">{q.options.map((option, index) => <li key={option}>
              {option} {q.correct_answers.includes(index) && <b className="draft-tag">Correct</b>}
            </li>)}</ol>
            {q.explanation && <p className="explanation">Explanation &middot; {q.explanation}</p>}
            <div className="draft-bar">
              <button disabled={busy || i === 0} onClick={() => move(i, -1)}>Move up</button>
              <button disabled={busy || i === items.length - 1} onClick={() => move(i, 1)}>Move down</button>
              {q.bank_question ? <small>In question bank</small> : q.origin_draft_id ? <small>Approved AI copy</small> :
                <button disabled={busy || !validMarks(q.marks)} onClick={() => {
                  setError('')
                  setSaving(q)
                  window.scrollTo(0, 0)
                }}>Save to bank</button>}
              <button disabled={busy} onClick={() => edit(q)}>Edit</button>
              <button className="remove" disabled={busy} onClick={() => {
                if (window.confirm('Delete question ' + q.position + ' from this draft?')) mutate(q.id + '/', 'DELETE')
              }}>Delete</button>
            </div>
          </article>)}
        </>)}
      </>}
  </section>
}
