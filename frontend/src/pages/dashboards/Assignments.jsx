import { useEffect, useState } from 'react'
import { api } from '../../api'

function Choice({ label, items, value, choose, required, disabled }) {
  return <label>{label}
    <select value={value || ''} required={required} disabled={disabled}
      onChange={event => choose(Number(event.target.value))}>
      <option value="">{required ? 'Choose ' + label.toLowerCase() : 'All'}</option>
      {items.map(item => <option key={item.id} value={item.id}>
        {item.code ? item.code + ' · ' : ''}{item.name}
      </option>)}
    </select>
  </label>
}

function Targets({ data, values, change, candidate, required = false }) {
  const { department, programme, batch, subject } = values
  const eligible = item => !required || item.available
  const selected = data.batches.find(row => row.id === batch)
  const subjects = data.subjects.filter(row => eligible(row) && (required
    ? row.semester === selected?.current_semester
    : row.links.programme.id === programme))
  return <>
    <Choice label="Department" items={data.departments.filter(eligible)} value={department}
      required={required} choose={department => change({ department })} />
    <Choice label="Programme" disabled={!department} value={programme} required={required}
      items={data.programmes.filter(row => eligible(row) && row.department === department)}
      choose={programme => change({ department, programme })} />
    <Choice label="Batch" disabled={!programme} value={batch} required={required}
      items={data.batches.filter(row => eligible(row) && row.programme === programme)}
      choose={batch => change({ department, programme, batch })} />
    {!candidate && <Choice label="Subject" disabled={!batch} value={subject} required={required}
      items={subjects} choose={subject => change({ ...values, subject })} />}
    {required && selected && <p>Current semester · {selected.links.current_semester.name}
      {!candidate && !subjects.length && ' — No active subjects in this semester.'}</p>}
  </>
}

function entryFor(user, record) {
  return { user: user.id, roll_number: record?.roll_number || '', registration_number: record?.registration_number || '' }
}

function AssignmentForm({ data, candidate, editor, cancel, busy, submit }) {
  const { record, users, target } = editor
  const [values, change] = useState(target)
  const [entries, setEntries] = useState(users.map(user => entryFor(user, record)))
  function field(index, key, label, maxLength) {
    return <label>{label}<input required={key === 'roll_number'} maxLength={maxLength}
      value={entries[index][key]} onChange={event => setEntries(entries.map((entry, i) =>
        index === i ? { ...entry, [key]: event.target.value } : entry))} /></label>
  }
  function save(event) {
    event.preventDefault()
    if ((record || users.length > 1) && !window.confirm(record
      ? 'Save this change? The previous record will remain in history.'
      : 'Confirm assignment of ' + users.length + ' accounts?')) return
    submit({ operation: record ? 'edit' : 'add', record: record?.id, batch: values.batch,
      subject: values.subject || undefined, entries: candidate ? entries : entries.map(({ user }) => ({ user })) })
  }
  return <form className="panel academic-editor" onSubmit={save}>
    <h2>{record ? 'Edit' : 'New'} {candidate ? 'enrollment' : 'allocation'} ({users.length})</h2>
    <div className="academic-grid"><Targets {...{ data, candidate, values, change }} required /></div>
    {users.map((user, i) => <div className="academic-grid assignment-entry" key={user.id}>
      <strong>{user.username}</strong>
      {candidate && <>
        {field(i, 'roll_number', 'Roll number', 48)}
        {field(i, 'registration_number', 'Registration number (optional)', 80)}
      </>}
    </div>)}
    <div className="tools">
      <button disabled={busy}>{busy ? 'Saving…' : candidate ? 'Save enrollment' : 'Save allocation'}</button>
      <button disabled={busy} className="plain" type="button" onClick={cancel}>Cancel</button>
    </div>
  </form>
}

function targetFor(batch, subject) {
  return { department: batch.links.department.id, programme: batch.programme, batch: batch.id, subject: subject?.id }
}

export default function Assignments({ data, base, candidate }) {
  const path = base + (candidate ? 'enrollments/' : 'allocations/')
  const [directory, setDirectory] = useState(null)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [filters, filter] = useState({})
  const [selection, select] = useState([])
  const [editor, edit] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const activeLabel = candidate ? 'Enrolled' : 'Allocated'
  const emptyLabel = candidate ? 'Unenrolled' : 'Unallocated'

  useEffect(() => {
    const controller = new AbortController()
    api(path, { signal: controller.signal }).then(setDirectory).catch(err => {
      if (!controller.signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [path])

  function open(form) {
    setMessage('')
    setError('')
    edit(form)
  }

  async function submit(body) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      setDirectory(await api(path, { method: 'POST', data: body }))
      edit(null)
      select([])
      setStatus('')
      filter({})
      setMessage((candidate ? 'Enrollment' : 'Allocation') + ' records updated.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  if (!directory) return error ? <p role="alert">{error}</p> : <p>Loading accounts…</p>
  if (editor) return <>
    {error && <p role="alert">{error}</p>}
    <AssignmentForm {...{ data, candidate, editor, busy, submit }} cancel={() => open(null)} />
  </>

  const batches = new Map(data.batches.map(item => [item.id, item]))
  const subjects = new Map(data.subjects.map(item => [item.id, item]))
  const grouped = new Map(directory.users.map(user => [user.id, []]))
  for (const row of directory.rows) grouped.get(row.user_id)?.push(row)
  const list = directory.users.flatMap(user => {
    const records = grouped.get(user.id)
    const current = records.filter(row => !row.ended_at)
    const shown = status === 'history' ? records.filter(row => row.ended_at) : current.length ? current : [null]
    return shown.map(record => {
      const batch = batches.get(record?.batch_id)
      const subject = subjects.get(record?.subject_id)
      const semester = subject?.links.semester || batch?.links.current_semester
      const details = batch ? [batch.links.department.name, batch.links.programme.name, batch.name,
        candidate && record.ended_at ? null : semester.name, subject && subject.code + ' · ' + subject.name,
        record.roll_number && 'Roll ' + record.roll_number,
        record.registration_number && 'Registration ' + record.registration_number].filter(Boolean).join(' / ') : ''
      const blocked = !user.is_active || (record && (!batch?.available || (!candidate &&
        (!subject?.available || subject.semester !== batch.current_semester))))
      return { user, record, batch, subject, details, blocked }
    })
  }).filter(({ user, record, batch, subject, details }) =>
    (!filters.department || batch?.links.department.id === filters.department) &&
    (!filters.programme || batch?.programme === filters.programme) &&
    (!filters.batch || batch?.id === filters.batch) && (!filters.subject || subject?.id === filters.subject) &&
    (status !== 'active' || record) && (status !== 'none' || !record) &&
    [user.username, user.email, details].join(' ').toLowerCase().includes(search.trim().toLowerCase()))

  const selectable = ({ user, record }) => user.is_active && !record?.ended_at && (!candidate || !record)
  const visible = [...new Set(list.filter(selectable).map(item => item.user.id))]
  const selected = directory.users.filter(user => selection.includes(user.id))
  function toggle(row) {
    const operation = row.ended_at ? 'reactivate' : 'deactivate'
    if (window.confirm('Confirm ' + operation + '? Previous records will remain in history.')) {
      submit({ operation, record: row.id })
    }
  }

  return <>
    <div className="tools"><h2>{candidate ? 'Candidate Enrollment' : 'Examiner Allocation'} ({list.length})</h2>
      <button disabled={busy || !selection.length} onClick={() => open({ users: selected, target: {} })}>
        {candidate ? 'Enroll selected' : 'Allocate selected'} ({selection.length})
      </button>
    </div>
    <div className="academic-grid">
      <label>Search<input type="search" placeholder="Account or academic details" value={search}
        onChange={event => setSearch(event.target.value)} /></label>
      <label>Status<select value={status} onChange={event => { setStatus(event.target.value); select([]) }}>
        <option value="">All accounts</option><option value="active">{activeLabel}</option>
        <option value="none">{emptyLabel}</option><option value="history">Inactive / history</option>
      </select></label>
      <Targets data={data} candidate={candidate} values={filters} change={filter} />
      <button className="plain" onClick={() => { setSearch(''); filter({}); setStatus(''); select([]) }}>Clear filters</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    {busy && <p role="status">Updating records…</p>}
    {status !== 'history' && <div className="tools">
      <button className="plain" disabled={!visible.length}
        onClick={() => select(visible)}>Select all matching ({visible.length})</button>
      <button className="plain" disabled={!selection.length} onClick={() => select([])}>Clear selection</button>
    </div>}
    {!list.length ? <p>No matching records in this institution.</p> :
      <table className="assignments"><thead><tr><th>Account</th><th>Academic details</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>{list.map(item => {
          const { user, record, batch, subject, details, blocked } = item
          const ended = record?.ended_at
          return <tr key={record ? record.id : 'u' + user.id}>
            <td><label className="automatic">
              {selectable(item) && <input type="checkbox" checked={selection.includes(user.id)}
                onChange={event => select(event.target.checked ? [...selection, user.id] : selection.filter(id => id !== user.id))} />}
              {user.username}</label>{user.email}</td>
            <td>{details || '—'}
              {record && <p>{new Date(record.started_at).toLocaleString()}
                {ended && ' – ' + new Date(ended).toLocaleString()}</p>}</td>
            <td><span className={record && !ended && !blocked ? 'active' : 'inactive'}>
              {ended ? 'Inactive' : !user.is_active ? 'Account inactive' : blocked ? 'Academic record inactive' :
                record ? activeLabel : emptyLabel}</span></td>
            <td><div className="tools">
              {!ended && user.is_active && <button className="plain" disabled={busy}
                onClick={() => open({ users: [user], record, target: batch?.available ? targetFor(batch, subject) : {} })}>
                {record ? candidate ? 'Edit / transfer' : 'Edit' : candidate ? 'Enroll' : 'Allocate'}
              </button>}
              {record && <button className="plain" disabled={busy || Boolean(ended && blocked)}
                onClick={() => toggle(record)}>{ended ? 'Reactivate' : 'Deactivate'}</button>}
            </div></td>
          </tr>
        })}</tbody>
      </table>}
  </>
}
