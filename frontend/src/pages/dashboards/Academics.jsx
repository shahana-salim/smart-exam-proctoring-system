import { useEffect, useState } from 'react'
import { api } from '../../api'
import './Academics.css'
import Assignments from './Assignments'

const sections = {
  departments: { label: 'Department', path: [] },
  programmes: { label: 'Programme', path: ['department'] },
  semesters: { label: 'Semester', path: ['department', 'programme'] },
  batches: { label: 'Batch', path: ['department', 'programme', 'current_semester'] },
  subjects: { label: 'Subject', path: ['department', 'programme', 'semester'] },
}
const fields = {
  departments: ['code'],
  programmes: ['code', 'duration_months', 'semester_count'],
  semesters: ['number'],
  batches: ['admission_year', 'completion_year'],
  subjects: ['code'],
}
const labels = {
  department: 'Department', programme: 'Programme', semester: 'Semester',
  current_semester: 'Current semester', number: 'Semester number',
  duration_months: 'Duration (months)', semester_count: 'Number of semesters',
  admission_year: 'Admission year', completion_year: 'Expected completion year',
}
const plural = key => key === 'batches' ? 'Batches' : sections[key].label + 's'
const resource = field => field === 'current_semester' ? 'semesters' : field + 's'
const title = item => (item.code ? item.code + ' · ' : item.number ? item.number + ' · ' : '') + item.name

// Resolve the hierarchy once for filtering, contextual labels and effective availability.
function catalog(records, active) {
  const result = {}
  const index = {}
  for (const [key, { path }] of Object.entries(sections)) {
    result[key] = records[key].map(row => {
      const links = {}
      for (const field of [...path].reverse()) {
        const id = row[field] ?? (field === 'department' ? links.programme.department : links.semester.programme)
        links[field] = index[resource(field)][id]
      }
      const parentsActive = active && Object.values(links).every(parent => parent.is_active)
      return { ...row, links, parentsActive, available: parentsActive && row.is_active }
    })
    index[key] = Object.fromEntries(result[key].map(item => [item.id, item]))
  }
  return result
}

function Selectors({ path, data, values, change, editing, form = false }) {
  return path.map((field, i) => {
    const previous = path[i - 1]
    const locked = editing && field !== 'current_semester'
    const choices = data[resource(field)].filter(row =>
      (!previous || row[previous] === values[previous]) &&
      (!form || row.available || (editing && row.id === editing[field])))
    return <label key={field}>{labels[field]}
      <select name={field} value={values[field] || ''} required={form}
        disabled={locked || Boolean(previous && !values[previous])}
        onChange={event => {
          const next = { ...values, [field]: Number(event.target.value) }
          path.slice(i + 1).forEach(key => delete next[key])
          change(next)
        }}>
        <option value="">{form ? 'Select ' + labels[field].toLowerCase() : 'All'}</option>
        {choices.map(row => <option key={row.id} value={row.id}>{title(row)}{!row.available && ' (inactive)'}</option>)}
      </select>
      {form && !choices.length && (!previous || values[previous]) &&
        <span>Create or activate a {labels[field].toLowerCase()} first.</span>}
    </label>
  })
}

function Editor({ kind, data, editing, filters, save, cancel, busy }) {
  const { label, path } = sections[kind]
  const [values, change] = useState(() => {
    if (editing.id) return Object.fromEntries(path.map(key => [key, editing.links[key].id]))
    const initial = {}
    for (const key of path) {
      if (!data[resource(key)].some(row => row.id === filters[key] && row.available)) break
      initial[key] = filters[key]
    }
    return initial
  })
  function submit(event) {
    event.preventDefault()
    if (kind === 'batches' && editing.id && editing.current_semester !== values.current_semester &&
      !window.confirm('Change the current semester? Candidates will follow the batch. Existing examiner allocations will close and must be assigned again.')) return
    const body = Object.fromEntries(new FormData(event.currentTarget))
    for (const key of path) delete body[key]
    const parent = kind === 'batches' ? 'programme' : path.at(-1)
    if (!editing.id && parent) body[parent] = values[parent]
    if (kind === 'batches') body.current_semester = values.current_semester
    if (body.generate_semesters) body.generate_semesters = true
    save(body, editing.id)
  }
  return <form className="panel academic-editor" onSubmit={submit}>
    <h2>{editing.id ? 'Edit' : 'New'} {label.toLowerCase()}</h2>
    <div className="academic-grid">
      <Selectors {...{ path, data, values, change }} editing={editing.id && editing} form />
      <label>{label} name<input name="name" required maxLength={180} defaultValue={editing.name} /></label>
      {fields[kind].map(key => key === 'code'
        ? <label key={key}>{label} code<input name={key} required maxLength={32} defaultValue={editing.code} /></label>
        : <label key={key}>{labels[key]}<input name={key} type="number" required defaultValue={editing[key]}
          min={key.endsWith('year') ? 1000 : 1}
          max={key === 'number' ? data.programmes.find(row => row.id === values.programme)?.semester_count :
            key === 'semester_count' ? 100 : key.endsWith('year') ? 9999 : 32767} /></label>)}
    </div>
    {kind === 'programmes' && !editing.id && <label className="automatic">
      <input type="checkbox" name="generate_semesters" defaultChecked /> Generate all semesters automatically
    </label>}
    <div className="tools">
      <button disabled={busy}>{busy ? 'Saving…' : 'Save ' + label.toLowerCase()}</button>
      <button disabled={busy} className="plain" type="button" onClick={cancel}>Cancel</button>
    </div>
  </form>
}

function details(kind, row) {
  const parts = sections[kind].path.map(key => title(row.links[key]))
  if (kind === 'programmes') parts.push(row.duration_months + ' months', row.semester_count + ' semesters')
  if (kind === 'batches') parts.push(row.admission_year + ' – ' + row.completion_year)
  return parts.join(' / ')
}

function Directory({ data, institution, update }) {
  const [kind, setKind] = useState('departments')
  const [editing, edit] = useState(null)
  const [filters, filter] = useState({})
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const { label, path } = sections[kind]
  const rows = data[kind].filter(row =>
    path.every(field => !filters[field] || row.links[field].id === filters[field]) &&
    (!filters.status || filters.status === (row.available ? 'active' : row.is_active ? 'blocked' : 'inactive')) &&
    (title(row) + ' ' + details(kind, row)).toLowerCase().includes(filters.search?.trim().toLowerCase() || ''))

  function open(item) {
    setError('')
    setMessage('')
    edit(item)
  }

  async function save(body, id) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const item = await api('institutions/' + institution.id + '/academics/' + kind + '/' + (id ? id + '/' : ''),
        { method: id ? 'PATCH' : 'POST', data: body })
      await update()
      edit(null)
      if (editing) filter({})
      setMessage(label + ' “' + item.name + '” ' + (body.is_active === false ? 'deactivated' :
        body.is_active ? 'reactivated' : 'saved') + '.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function toggle(row) {
    const prompt = row.is_active ? 'Deactivate “' + row.name + '”? Existing records will be retained. New allocations will be blocked.' :
      'Reactivate “' + row.name + '”?'
    if (window.confirm(prompt)) save({ is_active: !row.is_active }, row.id)
  }

  return <>
    <div className="academic-tabs">
      {Object.keys(sections).map(key => <button key={key} disabled={busy}
        aria-pressed={kind === key} className={kind === key ? '' : 'plain'}
        onClick={() => { setKind(key); filter({}); open(null) }}>
        {plural(key)} <strong>{data[key].length}</strong>
      </button>)}
    </div>
    {!institution.is_active && <p>Inactive institution. Reactivate it to add academic records.</p>}
    {message && <p role="status">{message}</p>}
    {error && <p role="alert">{error}</p>}
    {editing ? <Editor {...{ kind, data, editing, filters, save, busy }} cancel={() => open(null)} /> : <>
      <div className="tools"><h2>{plural(kind)} ({rows.length})</h2>
        <button disabled={busy || !institution.is_active} onClick={() => open({})}>Add {label.toLowerCase()}</button>
      </div>
      <div className="academic-grid">
        <label>Search<input type="search" placeholder="Name, code or details" value={filters.search || ''}
          onChange={event => filter({ ...filters, search: event.target.value })} /></label>
        <Selectors path={path} data={data} values={filters} change={filter} />
        <label>Status<select value={filters.status || ''} onChange={event => filter({ ...filters, status: event.target.value })}>
          <option value="">All statuses</option><option value="active">Active</option>
          <option value="inactive">Inactive</option><option value="blocked">Parent inactive</option>
        </select></label>
        <button className="plain" onClick={() => filter({})}>Clear filters</button>
      </div>
      {busy && <p role="status">Updating records…</p>}
      {!rows.length ? <p className="panel">{data[kind].length ? 'No matching records. Try clearing the filters.' :
        'No ' + plural(kind).toLowerCase() + ' yet.'}</p> :
        <table><thead><tr><th>{label}</th>{path.length > 0 && <th>Details</th>}<th>Status</th><th>Actions</th></tr></thead>
          <tbody>{rows.map(row => <tr key={row.id}>
            <td><strong>{title(row)}</strong></td>
            {path.length > 0 && <td>{details(kind, row)}</td>}
            <td><span className={row.available ? 'active' : 'inactive'}>
              {row.available ? 'Active' : row.is_active ? 'Parent inactive' : 'Inactive'}
            </span></td>
            <td><div className="tools">
              <button className="plain" disabled={busy} onClick={() => open(row)}>Edit</button>
              <button className="plain" disabled={busy || (!row.is_active && !row.parentsActive)}
                onClick={() => toggle(row)}>{row.is_active ? 'Deactivate' : 'Reactivate'}</button>
            </div></td>
          </tr>)}</tbody>
        </table>}
    </>}
  </>
}

function Structure({ institution }) {
  const [section, setSection] = useState('Academic Structure')
  const [records, setRecords] = useState(null)
  const [error, setError] = useState('')
  const path = 'institutions/' + institution.id + '/academics/'
  useEffect(() => {
    const controller = new AbortController()
    api(path, { signal: controller.signal }).then(setRecords).catch(err => {
      if (!controller.signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [path])
  if (error) return <p role="alert">{error}</p>
  if (!records) return <p role="status">Loading academic structure…</p>
  const data = catalog(records, institution.is_active)
  return <>
    <nav aria-label="Academic sections" className="academic-sections">
      {['Academic Structure', 'Candidate Enrollment', 'Examiner Allocation'].map(name =>
        <button key={name} aria-current={section === name ? 'page' : undefined}
          onClick={() => setSection(name)}>{name}</button>)}
    </nav>
    {section === 'Academic Structure'
      ? <Directory data={data} institution={institution} update={async () => setRecords(await api(path))} />
      : <Assignments key={section} data={data} base={path} candidate={section === 'Candidate Enrollment'} />}
  </>
}

export default function Academics({ institutions }) {
  const [id, setId] = useState('')
  const institution = institutions.find(item => String(item.id) === id)
  return <section className="academics">
    <div className="tools">
      <h2>Academic Management</h2>
      <label>Institution<select value={id} onChange={event => setId(event.target.value)}>
        <option value="">Choose an institution</option>
        {institutions.map(item => <option key={item.id} value={item.id}>{item.name} ({item.code})</option>)}
      </select></label>
    </div>
    {institution ? <Structure key={id} institution={institution} /> :
      <p>{institutions.length ? 'Select an institution to manage its curriculum and batches.' : 'Add an institution first.'}</p>}
  </section>
}
