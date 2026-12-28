import { useEffect, useState } from 'react'
import { api } from '../../api'
import './Admin.css'
import Academics from './Academics'

function InstitutionForm({ institution, save, cancel, busy }) {
  return <form className="panel" onSubmit={event => {
    event.preventDefault()
    save(Object.fromEntries(new FormData(event.currentTarget)))
  }}>
    <h2>{institution.id ? 'Edit institution' : 'New institution'}</h2>
    <label>Institution name<input required name="name" maxLength={180} defaultValue={institution.name} /></label>
    <label>Institution code<input required name="code" pattern="[A-Za-z0-9_\-]+" maxLength={32}
      title="Letters, numbers, hyphens and underscores" defaultValue={institution.code} /></label>
    <label>Contact email<input required name="contact_email" type="email" maxLength={254} defaultValue={institution.contact_email} /></label>
    <div className="tools">
      <button disabled={busy}>Save institution</button>
      <button disabled={busy} className="plain" type="button" onClick={cancel}>Cancel</button>
    </div>
  </form>
}

function InstitutionSelect({ institutions }) {
  return <label>Institution
    <select name="institution" required defaultValue="">
      <option value="" disabled>Choose an active institution</option>
      {institutions.filter(item => item.is_active).map(item =>
        <option key={item.id} value={item.id}>{item.name} ({item.code})</option>)}
    </select>
  </label>
}

function Accounts({ institutions, members, busy, mutate }) {
  const [issued, setIssued] = useState(null)
  return <>
    {issued ? <section className="panel" role="status">
      <h2>Temporary password for {issued.username}</h2>
      <code>{issued.temporary_password}</code>
      <p>This password is shown once. Verify the recipient and share it through a private credential channel. A password change is required at first login.</p>
      <button onClick={() => setIssued(null)}>Dismiss password</button>
    </section> :
      <form className="panel" onSubmit={event => {
        event.preventDefault()
        mutate('members/', 'POST', Object.fromEntries(new FormData(event.currentTarget)), setIssued)
      }}>
        <h2>Issue an account</h2>
        <InstitutionSelect institutions={institutions} />
        <label>Role<select name="role"><option value="EXAMINER">Examiner</option><option value="CANDIDATE">Candidate</option></select></label>
        <label>Username<input name="username" required maxLength={150} /></label>
        <label>Email<input name="email" type="email" required maxLength={254} /></label>
        <button disabled={busy}>Create account</button>
      </form>}
    {members.map(member => <article key={member.id}>
      <div><strong>{member.username}</strong><p>{member.role} &middot; {member.email}</p></div>
      {member.institution ? <span>{institutions.find(i => i.id === member.institution)?.code}</span> :
        <form onSubmit={event => {
          event.preventDefault()
          const data = Object.fromEntries(new FormData(event.currentTarget))
          if (window.confirm('Confirm you verified this existing account. Assignment enables access with its existing password and cannot be changed here.')) {
            mutate('members/' + member.id + '/assign/', 'PUT', data)
          }
        }}>
          <p>Unassigned legacy account</p>
          <InstitutionSelect institutions={institutions} />
          <button disabled={busy}>Assign account</button>
        </form>}
    </article>)}
  </>
}

export default function AdminDashboard({ user, onLogout }) {
  const [tab, setTab] = useState('Institutions')
  const [editing, setEditing] = useState(null)
  const [records, setRecords] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    Promise.all(['institutions/', 'members/', 'admin/enquiries/'].map(path => api(path, { signal })))
      .then(([institutions, members, enquiries]) => {
        if (!signal.aborted) setRecords({ institutions, members, enquiries })
      })
      .catch(err => { if (!signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [revision])

  async function mutate(path, method, data, success) {
    setBusy(true)
    setError('')
    try {
      const result = await api(path, { method, data })
      success?.(result)
      setRevision(value => value + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function toggle(item) {
    if (item.is_active && !window.confirm('Deactivate ' + item.name + '? All associated users will lose access.')) return
    mutate('institutions/' + item.id + '/', 'PATCH', { is_active: !item.is_active })
  }

  return <div className="operator">
    <header><strong>Smart Exam Proctoring</strong><span>{user.username}</span><button className="plain" onClick={onLogout}>Logout</button></header>
    <main>
      <small>PLATFORM MANAGEMENT</small>
      <h1>Administrator Dashboard</h1>
      <nav>
        {['Institutions', 'Academic Management', 'Accounts', 'Enquiries'].map(label =>
          <button key={label} disabled={busy} aria-current={tab === label ? 'page' : undefined}
            onClick={() => { setEditing(null); setTab(label); setError(''); setRevision(v => v + 1) }}>{label}</button>)}
      </nav>
      {!records && !error && <p>Loading records...</p>}
      {error && <p role="alert">{error}</p>}
      {records && tab === 'Institutions' && (editing ?
        <InstitutionForm institution={editing} busy={busy} cancel={() => { setEditing(null); setError('') }}
          save={data => mutate(editing.id ? 'institutions/' + editing.id + '/' : 'institutions/',
            editing.id ? 'PATCH' : 'POST', data, () => setEditing(null))} /> :
        <>
          <div className="tools"><h2>Institutions ({records.institutions.length})</h2>
            <button onClick={() => setEditing({})}>Add institution</button></div>
          {!records.institutions.length && <p>Add your first institution to start issuing accounts.</p>}
          {records.institutions.map(item => <article key={item.id}>
            <div><strong>{item.name}</strong><p>{item.code} &middot; {item.contact_email}</p></div>
            <span className={item.is_active ? 'active' : 'inactive'}>{item.is_active ? 'Active' : 'Inactive'}</span>
            <button className="plain" onClick={() => setEditing(item)}>Edit</button>
            <button className="plain" disabled={busy} onClick={() => toggle(item)}>{item.is_active ? 'Deactivate' : 'Reactivate'}</button>
          </article>)}
        </>)}
      {records && tab === 'Academic Management' && <Academics institutions={records.institutions} />}
      {records && tab === 'Accounts' && <Accounts {...records} busy={busy} mutate={mutate} />}
      {records && tab === 'Enquiries' && <>
        <h2>Institutional enquiries ({records.enquiries.length})</h2>
        {records.enquiries.map(item => <article key={item.id}>
          <div><strong>{item.institution_name}</strong><p>{item.email} &middot; {new Date(item.created_at).toLocaleString()}</p>
            <p>{item.message}</p></div>
        </article>)}
      </>}
    </main>
  </div>
}
