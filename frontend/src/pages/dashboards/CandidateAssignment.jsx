import { useEffect, useState } from 'react'
import { api } from '../../api'

export function AcademicSelection({ exam, target, change }) {
  const [options, setOptions] = useState(null)
  const [error, setError] = useState('')
  const [programme, setProgramme] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    api('examinations/academic-options/', { signal: controller.signal }).then(setOptions)
      .catch(err => { if (!controller.signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [])
  if (error) return <p role="alert">{error} Existing links will be preserved.</p>
  if (!options) return <p>Loading academic options…</p>
  const subject = target ? target.subject : exam.academic_subject
  const ids = target ? target.allocations : (exam.batches || []).map(row => row.allocation)
  const current = programme ?? options.find(row => row.subject_id === subject)?.programme_id
  const unique = (items, key) => [...new Map(items.map(row => [row[key], row])).values()]
  const subjects = unique(options.filter(row => row.programme_id === current), 'subject_id')
  const batches = options.filter(row => row.subject_id === subject)
  const expired = ids.filter(id => !batches.some(row => row.id === id))
  return <fieldset>
    <legend>Academic selection</legend>
    {exam.original_subject && <p>Original subject · {exam.original_subject}</p>}
    <p>{options.length ? 'You can finish linking a draft later.' :
      'No active allocations. You can save an unlinked draft.'}</p>
    <div className="draft-grid">
      <label>Programme<select value={current || ''} onChange={event => {
        setProgramme(Number(event.target.value))
        change({ subject: null, allocations: [] })
      }}>
        <option value="">No programme selected</option>
        {unique(options, 'programme_id').map(row => <option key={row.programme_id} value={row.programme_id}>
          {row.department} · {row.programme}
        </option>)}
      </select></label>
      <label>Academic subject<select disabled={!current} value={subject || ''}
        onChange={event => change({ subject: Number(event.target.value) || null, allocations: [] })}>
        <option value="">No subject selected</option>
        {subjects.map(row => <option key={row.subject_id} value={row.subject_id}>
          {row.code} · {row.subject} · {row.semester}
        </option>)}
      </select></label>
    </div>
    {batches.length > 0 && <div className="draft-grid">
      {batches.map(row => <label className="preference" key={row.id}>
        <input type="checkbox" checked={ids.includes(row.id)} onChange={event => change({ subject,
          allocations: event.target.checked ? [...ids, row.id] : ids.filter(id => id !== row.id) })} />
        {row.batch}
      </label>)}
    </div>}
    {(expired.length > 0 || (subject && !batches.length)) && <div role="alert">
      <p>Previous selection is no longer authorized. You can keep it while editing other details or remove unavailable links.</p>
      <button type="button" onClick={() => change({ subject: batches.length ? subject : null,
        allocations: ids.filter(id => !expired.includes(id)) })}>Clear unavailable links</button>
    </div>}
  </fieldset>
}

export default function CandidateAssignment({ exam, onRefresh }) {
  const [roster, setRoster] = useState(null)
  const [search, setSearch] = useState('')
  const [batch, setBatch] = useState('')
  const [assigned, setAssigned] = useState(false)
  const [selection, select] = useState([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, reload] = useState(0)
  const path = 'examinations/' + exam.id + '/candidates/'
  useEffect(() => {
    const controller = new AbortController()
    api(path, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setRoster(result)
    }).catch(err => { if (!controller.signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [path, revision])

  async function submit(ids, wholeBatch = false) {
    const action = assigned ? 'Remove' : 'Assign'
    if (!window.confirm(action + ' ' + ids.length + ' candidate(s)' +
      (wholeBatch ? ' from this entire batch, including matches outside the search' : '') + '?')) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await api(path, { method: 'POST', data: { operation: assigned ? 'remove' : 'assign', ids } })
      setRoster(updated)
      select([])
      setNotice(ids.length + (assigned ? ' removed.' : ' assigned.'))
      onRefresh({ ...exam, assigned_count: updated.rows.filter(row => row.assignment).length })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const rows = roster?.rows || []
  const issues = rows.filter(row => row.issue)
  const assignedRows = rows.filter(row => row.assignment)
  const available = rows.filter(row => !row.assignment)
  const filtered = (assigned ? assignedRows : available).filter(row =>
    (!batch || row.batch_id === Number(batch)) &&
    [row.name, row.roll, row.batch, row.programme, row.semester].join(' ').toLowerCase().includes(search.toLowerCase().trim()))
  const identifier = row => assigned ? row.assignment : row.enrollment
  const batchIds = available.filter(row => row.batch_id === Number(batch)).map(identifier)
  const unauthorized = exam.batches.filter(item => !roster?.authorized.includes(item.allocation))
  const all = filtered.length > 0 && filtered.every(row => selection.includes(identifier(row)))
  function toggle(ids, checked) {
    select(checked ? [...new Set([...selection, ...ids])] : selection.filter(id => !ids.includes(id)))
  }
  return <fieldset className="exam-roster" disabled={busy}>
    <legend>Candidate Assignment</legend>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!exam.batches.length ? <p>Edit this draft to choose an allocated subject and batches.</p> : <>
      <button type="button" onClick={() => {
        select([]); setError(''); setNotice(''); setRoster(null); reload(value => value + 1)
      }}>Refresh eligibility</button>
      {!roster && !error && <p>Loading candidates…</p>}
      {roster && <>
        <p>{rows.length - issues.length} eligible · {assignedRows.length} assigned · {available.length} available to assign</p>
        {unauthorized.length > 0 && <p role="alert">Unavailable allocations: {unauthorized.map(row => row.name).join(', ')}. Edit the draft to update its links.</p>}
        {issues.length > 0 && <p role="alert">{issues.length} assigned candidate(s) are no longer eligible. Review the Assigned list before publishing.</p>}
        <div className="draft-bar">
          {['Available', 'Assigned'].map((name, i) => <button key={name} aria-pressed={assigned === Boolean(i)}
            className={assigned === Boolean(i) ? 'save' : ''} onClick={() => {
              if (assigned !== Boolean(i)) { setAssigned(Boolean(i)); select([]); setNotice(''); setError('') }
            }}>{name} ({i ? assignedRows.length : available.length})</button>)}
        </div>
        <div className="draft-grid">
          <label>Search candidates<input type="search" value={search} placeholder="Name, roll number or batch"
            onChange={event => setSearch(event.target.value)} /></label>
          <label>Batch filter<select value={batch} onChange={event => setBatch(event.target.value)}>
            <option value="">All selected batches</option>
            {exam.batches.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
        </div>
        <div className="draft-bar">
          <button disabled={!selection.length} className={assigned ? 'remove' : 'save'}
            onClick={() => submit(selection)}>{assigned ? 'Remove selected' : 'Assign selected'} ({selection.length})</button>
          {!assigned && batch && <button disabled={!batchIds.length}
            onClick={() => submit(batchIds, true)}>Assign entire batch ({batchIds.length})</button>}
          {selection.length > 0 && <button onClick={() => select([])}>Clear selection</button>}
        </div>
        {busy && <p role="status">Updating assignments…</p>}
        {!filtered.length ? <p>No matching {assigned ? 'assigned' : 'available'} candidates.</p> : <>
          <label className="preference"><input type="checkbox" checked={all}
            onChange={event => toggle(filtered.map(identifier), event.target.checked)} />Select all matching ({filtered.length})</label>
          <div className="candidate-list">
            {filtered.map(row => <label className="preference" key={identifier(row)}>
              <input type="checkbox" checked={selection.includes(identifier(row))}
                onChange={event => toggle([identifier(row)], event.target.checked)} />
              <span><strong>{row.name} · Roll {row.roll}</strong>
                <span>{row.programme} / {row.batch} / {row.semester}</span>
                {row.issue && <span className="invalid-mark">{row.issue}</span>}
              </span>
            </label>)}
          </div>
        </>}
      </>}
    </>}
  </fieldset>
}
