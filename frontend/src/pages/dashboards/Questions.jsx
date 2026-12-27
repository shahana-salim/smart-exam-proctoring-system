import MarksInput from './MarksInput'
import { displayMarks, marksHint, validMarks } from './marks'
import { useEffect, useState } from 'react'
import { api } from '../../api'
import './Questions.css'

const kinds = { SINGLE: 'Single-answer MCQ', MULTIPLE: 'Multiple-answer MCQ', TRUE_FALSE: 'True / False' }
const levels = { EASY: 'Easy', MEDIUM: 'Medium', HARD: 'Hard' }

function Editor({ item, onSave, onCancel, busy, error }) {
  const [kind, setKind] = useState(item.kind || 'SINGLE')
  const [choices, setChoices] = useState(item.kind === 'TRUE_FALSE' ? ['', ''] : item.options || ['', ''])
  const [answers, setAnswers] = useState(item.correct_answers || [])
  const [warning, setWarning] = useState('')
  const binary = kind === 'TRUE_FALSE'
  const multiple = kind === 'MULTIPLE'
  const options = binary ? ['True', 'False'] : choices

  function remove(index) {
    setChoices(choices.filter((_, i) => i !== index))
    setAnswers(answers.filter(i => i !== index).map(i => i > index ? i - 1 : i))
  }

  function submit(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    if (!validMarks(data.marks)) return setWarning(marksHint)
    if (!data.text.trim()) return setWarning('Enter a question.')
    const trimmed = options.map(option => option.trim())
    if (trimmed.includes('')) return setWarning('Enter text for every option.')
    if (new Set(trimmed.map(value => value.toLowerCase())).size !== trimmed.length) {
      return setWarning('Each option must be distinct.')
    }
    if (multiple ? answers.length < 2 : answers.length !== 1) {
      return setWarning(multiple ? 'Select at least two correct answers.' : 'Select one correct answer.')
    }
    setWarning('')
    onSave({ ...data, kind, options: trimmed, correct_answers: answers })
  }

  return <form onSubmit={submit}>
    <h2>{item.id ? 'Edit question' : 'New question'}</h2>
    <fieldset disabled={busy}>
      <legend>Question details</legend>
      <div className="draft-grid">
        <label>Question type
          <select value={kind} onChange={event => {
            setKind(event.target.value)
            setAnswers([])
            setWarning('')
          }}>
            {Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label>Difficulty
          <select name="difficulty" defaultValue={item.difficulty || 'MEDIUM'}>
            {Object.entries(levels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
      </div>
      <label>Question text<textarea name="text" required rows={3} maxLength={5000} defaultValue={item.text} /></label>
      <MarksInput label="Marks" name="marks" initial={item.marks ?? 1} />
    </fieldset>
    <fieldset disabled={busy}>
      <legend>Options and correct answers</legend>
      <p>{multiple ? 'Check at least two correct options.' : 'Select the correct option.'}</p>
      {options.map((option, i) => <div className="choice" key={i}>
        <input type={multiple ? 'checkbox' : 'radio'} aria-label={'Correct option ' + (i + 1)}
          checked={answers.includes(i)} onChange={event => setAnswers(!multiple ? [i] :
            event.target.checked ? [...answers, i] : answers.filter(value => value !== i))} />
        {binary ? <span>{option}</span> :
          <input type="text" required maxLength={1000} value={option} placeholder={'Option ' + (i + 1)}
            aria-label={'Option ' + (i + 1)}
            onChange={event => setChoices(choices.map((value, j) => j === i ? event.target.value : value))} />}
        {!binary && choices.length > 2 && <button type="button" aria-label={'Remove option ' + (i + 1)}
          onClick={() => remove(i)}>&times;</button>}
      </div>)}
      {!binary && <button type="button" onClick={() => setChoices([...choices, ''])}>Add option</button>}
      <label>Answer explanation (optional)
        <textarea name="explanation" rows={2} maxLength={5000} defaultValue={item.explanation} />
      </label>
    </fieldset>
    {(warning || error) && <p role="alert">{warning || error}</p>}
    <div className="draft-bar">
      <button className="save" disabled={busy}>Save question</button>
      <button type="button" disabled={busy} onClick={onCancel}>Cancel</button>
    </div>
  </form>
}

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
  const [preview, setPreview] = useState(false)
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const path = 'examinations/' + exam.id + '/'
  const questions = path + 'questions/'

  function changeMode(next) {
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
    setError('')
    window.scrollTo(0, 0)
  }

  async function mutate(suffix, method, data) {
    setBusy(true)
    setError('')
    try {
      await api(questions + suffix, { method, data })
      if (editing) edit(null)
      changeMode(false)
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

  return <section className="drafts questions">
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
