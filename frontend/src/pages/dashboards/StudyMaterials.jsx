import { useEffect, useState } from 'react'
import { api } from '../../api'
import GenerationPanel from './GenerationPanel'
import MarksInput from './MarksInput'
import { validMarks, marksHint } from './marks'
import { kinds, levels } from './questionTypes'
import './StudyMaterials.css'

const path = 'study-materials/'

function PagePreview({ material }) {
  const [number, setNumber] = useState(1)
  const [page, setPage] = useState(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    api(path + material.id + '/pages/' + number + '/', { signal })
      .then(result => { if (!signal.aborted) setPage(result) })
      .catch(err => { if (!signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [material.id, number, retry])

  function choose(value) {
    setPage(null)
    setError('')
    setNumber(value)
  }

  return <section className="page-preview">
    <h2>Extracted text</h2>
    <div className="draft-bar">
      <button disabled={number === 1} onClick={() => choose(number - 1)}>Previous</button>
      <select aria-label="PDF page" value={number} onChange={event => choose(Number(event.target.value))}>
        {Array.from({ length: material.page_count }, (_, index) =>
          <option key={index} value={index + 1}>Page {index + 1} of {material.page_count}</option>)}
      </select>
      <button disabled={number === material.page_count} onClick={() => choose(number + 1)}>Next</button>
    </div>
    {error ? <p role="alert">{error}<button onClick={() => { setError(''); setRetry(retry + 1) }}>Retry</button></p> :
      !page ? <p role="status">Loading page...</p> :
        <div className="page-text" tabIndex={0} key={number}>
          {page.text || 'No selectable text on this page. Image recognition is unavailable.'}
        </div>}
  </section>
}

function Preferences({ material, onSaved, busy, setBusy, onDirty }) {
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  async function save(event) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    if (!validMarks(data.marks_per_question)) return setError(marksHint)
    setBusy(true)
    setError('')
    try {
      const result = await api(path + material.id + '/', { method: 'PATCH', data })
      onSaved(result)
      setSaved(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return <section>
    <h2>Question preferences</h2>
    <p>Save the settings for this PDF before requesting questions.</p>
    <form onSubmit={save} onChange={() => { onDirty(); setSaved(false); setError('') }}>
      <fieldset disabled={busy}>
        <label>Subject<input name="subject" maxLength={160} defaultValue={material.subject} required /></label>
        <label>Topic (optional)<input name="topic" maxLength={160} defaultValue={material.topic} /></label>
        <label>Question count<input name="question_count" type="number" min="1" max="100" required defaultValue={material.question_count} /></label>
        <label>Question type<select name="kind" defaultValue={material.kind}>
          {Object.entries({ ...kinds, MIXED: 'Mixed types' }).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
        </select></label>
        <label>Difficulty<select name="difficulty" defaultValue={material.difficulty}>
          {Object.entries({ ...levels, MIXED: 'Mixed difficulty' }).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
        </select></label>
        <MarksInput name="marks_per_question" label="Marks per question" initial={material.marks_per_question} />
      </fieldset>
      {saved && <p role="status">Preferences saved.</p>}
      {error && <p role="alert">{error}</p>}
      <button className="save" disabled={busy}>Save preferences</button>
    </form>
  </section>
}

export default function StudyMaterials({ institution }) {
  const [dirty, setDirty] = useState(false)
  const [files, setFiles] = useState(null)
  const [active, setActive] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [retry, setRetry] = useState(0)
  const selected = files?.find(row => row.id === active)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    api(path, { signal }).then(rows => {
      if (signal.aborted) return
      setFiles(rows)
      setActive(rows[0]?.id)
    }).catch(err => { if (!signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [retry])

  async function upload(event) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const file = data.get('file')
    if (!file.name.toLowerCase().endsWith('.pdf')) return setError('Choose a PDF file.')
    if (!file.size) return setError('The uploaded file is empty.')
    if (file.size > 10 * 1024 * 1024) return setError('The PDF must be 10 MiB or smaller.')
    setBusy(true)
    setUploading(true)
    setError('')
    try {
      const result = await api(path, { method: 'POST', data })
      form.reset()
      setFiles([result, ...files])
      setDirty(false)
      setActive(result.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
      setUploading(false)
    }
  }

  async function remove() {
    if (!window.confirm('Remove ' + selected.filename + ', its text, generation history and all review versions? Bank and exam copies will be kept.')) return
    setBusy(true)
    setError('')
    try {
      await api(path + active + '/', { method: 'DELETE' })
      const remaining = files.filter(row => row.id !== active)
      setFiles(remaining)
      setDirty(false)
      setActive(remaining[0]?.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return <div className="drafts materials">
    <section>
      <small>{institution}</small>
      <h2>PDF study materials</h2>
      <p>Upload a text-based PDF to review its contents page by page. Uploading alone does not send text to Google.</p>
      <form className="draft-bar" onSubmit={upload}>
        <input name="file" type="file" aria-label="Study material PDF" accept=".pdf,application/pdf"
          required disabled={busy || !files} onChange={() => setError('')} />
        <button className="save" disabled={busy || !files}>{uploading ? 'Extracting text...' : 'Upload PDF'}</button>
      </form>
      <small>Up to 10 MiB, 200 pages and 1,000,000 extracted characters. Scanned and password-protected files are unsupported.</small>
      {error && <p role="alert">{error}</p>}
      {!files && (error ? <button onClick={() => { setError(''); setRetry(retry + 1) }}>Retry</button> :
        <p>Loading materials...</p>)}
      {files?.length === 0 && <p className="draft-empty">Your uploaded materials will appear here.</p>}
      {selected && <>
        <label>My documents ({files.length})
          <select disabled={busy} value={active} onChange={event => { setDirty(false); setActive(Number(event.target.value)); setError('') }}>
            {files.map(row => <option value={row.id} key={row.id}>{row.filename} &middot; #{row.id}</option>)}
          </select>
        </label>
        <div className="draft-bar">
          <strong>{selected.filename}</strong>
          <span>{selected.page_count} {selected.page_count === 1 ? 'page' : 'pages'}</span>
          <span className="draft-tag">{selected.status === 'EXTRACTED' ? 'Text extracted' : 'Partial extraction'}</span>
          <button className="remove" onClick={remove} disabled={busy}>Remove PDF</button>
        </div>
        {selected.status === 'PARTIAL' && <p>Some pages have no selectable text. Original page numbers are preserved.</p>}
      </>}
    </section>
    {selected && <div className="material-workspace" key={active}>
      <PagePreview material={selected} />
      <Preferences onDirty={() => setDirty(true)} material={selected} busy={busy} setBusy={setBusy}
        onSaved={updated => { setDirty(false); setFiles(files.map(row => row.id === active ? updated : row)) }} />
    </div>}
    {selected && <GenerationPanel key={selected.id} material={selected} dirty={dirty} busy={busy} setBusy={setBusy} />}
  </div>
}
