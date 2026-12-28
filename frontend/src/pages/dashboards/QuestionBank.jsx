import { useEffect, useState } from 'react'
import { api } from '../../api'
import QuestionEditor from './QuestionEditor'
import { displayMarks } from './marks'
import { kinds, levels } from './questionTypes'
import './QuestionBank.css'

const path = 'question-bank/'
const labels = { subject: 'Subject', topic: 'Topic', difficulty: 'Difficulty', kind: 'Question type' }

function choices(rows, field) {
  const values = [...new Set(rows.map(row => row[field]))].sort()
  return values.map(value => <option key={value} value={value}>{value}</option>)
}

export default function QuestionBank({ institution, existing = [], origins = [], onImport, onCancel, busy, failure }) {
  const [rows, setRows] = useState(null)
  const [editor, setEditor] = useState(null)
  const [filters, setFilters] = useState({})
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api(path, { signal: controller.signal }).then(setRows).catch(err => {
      if (!controller.signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [retry])

  function open(item) {
    setNotice('')
    setError('')
    setEditor(item)
    window.scrollTo(0, 0)
  }

  function clear() {
    setQuery('')
    setFilters({})
  }

  async function change(item, data) {
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const result = await api(item.id ? path + item.id + '/' : path, {
        method: !data ? 'DELETE' : item.id ? 'PUT' : 'POST', data,
      })
      const rest = rows.filter(row => row.id !== item.id)
      setRows(result ? [result, ...rest] : rest)
      clear()
      open(null)
      setNotice(result ? 'Question saved to your bank.' : 'Bank question deleted. Existing exams are unchanged.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const search = query.trim().toLowerCase()
  const matches = rows?.filter(row =>
    [row.text, row.subject, row.topic].some(value => value.toLowerCase().includes(search)) &&
    Object.entries(filters).every(([field, value]) => !value || row[field] === value))
  const selectedMarks = rows?.reduce((sum, row) =>
    selected.includes(row.id) ? sum + Number(row.marks) : sum, 0)

  if (editor) return <section className="drafts questions">
    <small>QUESTION BANK</small>
    <QuestionEditor bank item={editor} onSave={data => change(editor, data)}
      onCancel={() => open(null)} error={error} busy={saving} />
  </section>

  return <section className="drafts questions bank">
    <small>{institution}</small>
    <div className="draft-bar">
      <h2>{onImport ? 'Import from question bank' : 'My question bank'}</h2>
      {onImport ? <button disabled={busy} onClick={onCancel}>Back to draft</button> :
        <button className="save" disabled={!rows || saving} onClick={() => open({})}>New bank question</button>}
    </div>
    <p>{onImport ? 'Select questions in the order you want them added. Each copy can be edited independently.' :
      'Reuse questions across drafts. Changes here apply only to future imports.'}</p>
    {notice && <p role="status">{notice}</p>}
    {(error || failure) && <p role="alert">{error || failure}</p>}
    {!rows && (error ? <button onClick={() => { setRetry(retry + 1); setError('') }}>Retry</button> :
      <p>Loading question bank...</p>)}
    {rows && <>
      <div className="bank-filters">
        <input type="search" aria-label="Search question bank" placeholder="Search questions, subjects or topics"
          value={query} onChange={event => setQuery(event.target.value)} />
        {Object.entries(labels).map(([field, label]) => {
          const options = field === 'kind' ? kinds : field === 'difficulty' ? levels : null
          return <label key={field}>{label}
            <select value={filters[field] || ''} onChange={event =>
              setFilters({ ...filters, [field]: event.target.value })}>
              <option value="">All</option>
              {options ? Object.entries(options).map(([key, text]) =>
                <option key={key} value={key}>{text}</option>) : choices(rows, field)}
            </select>
          </label>
        })}
      </div>
      <div className="draft-bar">
        <small>{matches.length} of {rows.length} questions</small>
        <button onClick={clear}>Clear filters</button>
      </div>
      {onImport && <div className="bank-selection">
        <strong>{selected.length} selected &middot; {displayMarks(selectedMarks)} marks</strong>
        <button disabled={busy || !selected.length} onClick={() => setSelected([])}>Clear selection</button>
        <button disabled={busy || !selected.length} className="save" onClick={() => onImport(selected)}>Import selected</button>
      </div>}
      {!matches.length && <p className="draft-empty">{rows.length ? 'No matching questions.' :
        'Your bank is empty. Create a bank question or save a question from a draft.'}</p>}
      {matches.map(row => {
        const linked = existing.includes(row.id) || (row.origin_draft_id && origins.includes(row.origin_draft_id))
        const index = selected.indexOf(row.id)
        return <article className="question-card" key={row.id}>
          <small>{row.subject} &middot; {row.topic}</small>
          <h3>{row.text}</h3>
          <p>{kinds[row.kind]} &middot; {levels[row.difficulty]} &middot; {displayMarks(row.marks)} marks</p>
          <details>
            <summary>Options and answers</summary>
            <ol type="A">{row.options.map((value, i) => <li key={value}>
              {value} {row.correct_answers.includes(i) && <b className="draft-tag">Correct</b>}
            </li>)}</ol>
            {row.explanation && <p className="explanation">{row.explanation}</p>}
          </details>
          {onImport ? <label className="choice">
            <input type="checkbox" disabled={busy || linked} checked={index !== -1}
              aria-label={'Select ' + row.text}
              onChange={event => setSelected(event.target.checked ? [...selected, row.id] :
                selected.filter(id => id !== row.id))} />
            {linked ? 'Already in draft' : index === -1 ? 'Select for import' : 'Selected #' + (index + 1)}
          </label> : <div className="draft-bar">
            <button disabled={saving} onClick={() => open(row)}>Edit</button>
            <button disabled={saving} className="remove" onClick={() => {
              if (window.confirm('Delete this bank question? Existing examination copies will be kept.')) change(row)
            }}>Delete</button>
          </div>}
        </article>
      })}
    </>}
  </section>
}
