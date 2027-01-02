import { useEffect, useState } from 'react'
import { api } from '../../api'
import Monitor from '../../proctoring/Monitor'
import './Taking.css'

function session(exam, render) {
  const base = 'assigned-examinations/' + exam + '/'
  let readiness, paper, key, end, lastSync, stopped, busy, confirming, submitting, conflict
  let queue = []
  let nextRetry = 0
  let message = 'Opening examination...'
  const remaining = () => Math.max(0, Math.ceil((end - performance.now()) / 1000))
  function draw() {
    if (!stopped) render({ readiness, busy, start: () => sync(true), paper: paper && { ...paper, items: paper.items?.map(item => ({ ...item })) }, seconds: remaining(), message, confirming, submitting,
      pending: queue.length, conflict, visit, submit, review, retry })
  }
  function apply(change) {
    const index = paper.items.findIndex(item => item.id === change.item)
    paper.current = index
    Object.assign(paper.items[index], change, { visited: true })
  }
  function persist() {
    try {
      if (queue.length) sessionStorage.setItem(key, JSON.stringify({ revision: paper.revision, queue }))
      else sessionStorage.removeItem(key)
    } catch { /* In-memory retries remain available when storage is disabled. */ }
  }
  function visit(index, changes = {}) {
    if (submitting || conflict || !remaining()) return
    const { id, selected, marked } = paper.items[index]
    const change = { item: id, selected, marked, ...changes }
    queue.push(change)
    apply(change)
    persist()
    message = 'Saving...'
    draw()
    sync()
  }
  function review(value) {
    confirming = value
    draw()
  }
  function submit() {
    if (queue.length || conflict || submitting) return
    if (paper.webcam_monitoring) window.dispatchEvent(new Event('attempt-submitting'))
    submitting = true
    draw()
    sync()
  }
  function retry() {
    if (conflict) {
      queue = []
      persist()
      location.reload()
    } else sync()
  }
  async function sync(starting = false) {
    if (readiness && starting !== true) return
    if (busy || stopped || (paper && paper.status !== 'ACTIVE')) return
    busy = true
    if (readiness) draw()
    try {
      do {
        const start = performance.now()
        const writing = paper && remaining() && !conflict && (queue.length || submitting)
        const data = writing && { revision: paper.revision, ...(queue[0] || { submit: true }) }
        const result = await api(base + (writing ? 'progress/' : 'attempt/'), {
          method: writing || readiness ? 'POST' : 'GET',
          data: readiness ? { confirm: true, camera_ready: true } : data || undefined, signal: AbortSignal.timeout(10000),
        })
        if (stopped) return
        if (result.status === 'READINESS') {
          readiness = result
          message = ''
          break
        }
        readiness = null
        lastSync = performance.now()
        end = start + Date.parse(result.deadline) - Date.parse(result.server_time)
        if (result.status !== 'ACTIVE') {
          paper = result
          try { sessionStorage.removeItem('webcam-events-' + paper.id) } catch { /* unavailable */ }
          queue = []
          submitting = false
          if (key) persist()
          break
        }
        if (!paper) {
          paper = result
          key = 'pending-attempt-' + paper.id
          let saved
          try { saved = JSON.parse(sessionStorage.getItem(key)) } catch { /* unavailable */ }
          if (saved) {
            queue = saved.queue
            if (saved.revision !== paper.revision) conflict = true
            else queue.forEach(apply)
          }
        } else if (writing) {
          paper.revision = result.revision
          queue.shift()
          persist()
        } else if (result.revision !== paper.revision) {
          if (queue.length || confirming) {
            conflict = true
            submitting = false
          } else paper = result
        }
        message = queue.length ? 'Saving...' : 'Saved'
        draw()
      } while (!conflict && remaining() && (queue.length || submitting))
    } catch (error) {
      if (readiness && !error.status && !stopped) {
        // A start request can succeed even when the response is lost.
        readiness = null
        message = 'Checking whether your examination started...'
        nextRetry = 0
        return
      }
      submitting = false
      nextRetry = performance.now() + 4000
      if (error.status === 409) {
        conflict = true
        // A lost acknowledgement can look like a competing write.
        try {
          const latest = await api(base + 'attempt/', { signal: AbortSignal.timeout(10000) })
          const saved = latest.items?.[latest.current]
          const first = queue[0]
          if (first && saved && latest.revision === paper.revision + 1 &&
              saved.id === first.item && saved.marked === first.marked &&
              JSON.stringify(saved.selected) === JSON.stringify(first.selected)) {
            paper.revision = latest.revision
            queue.shift()
            persist()
            conflict = false
            message = queue.length ? 'Saving...' : 'Saved'
            nextRetry = 0
            return
          }
        } catch { /* Retain the queue until the candidate resolves the conflict. */ }
      }
      if (error.status === 410) end = 0
      message = queue.length ? 'Save failed. Unsaved changes will retry.' : 'Connection failed. ' + error.message
    } finally {
      busy = false
      draw()
    }
  }
  function warn(event) {
    if (queue.length || submitting) {
      event.preventDefault()
      event.returnValue = true
    }
  }
  const timer = setInterval(() => {
    if (readiness || (paper && paper.status !== 'ACTIVE')) return
    draw()
    if (performance.now() >= nextRetry && (!paper || !remaining() ||
      (queue.length && !conflict) || performance.now() - lastSync > 15000)) sync()
  }, 1000)
  window.addEventListener('beforeunload', warn)
  window.addEventListener('online', sync)
  window.addEventListener('focus', sync)
  sync()
  return () => {
    stopped = true
    clearInterval(timer)
    window.removeEventListener('beforeunload', warn)
    window.removeEventListener('online', sync)
    window.removeEventListener('focus', sync)
  }
}

export default function Taking({ exam }) {
  const [view, render] = useState({})
  useEffect(() => session(exam, render), [exam])
  const { paper, seconds, message, visit, review, confirming, submit, submitting, pending, conflict, retry } = view
  const back = <a href="#">Return to dashboard</a>
  const { readiness } = view
  if (!paper && !readiness) return <main className="taking"><p>{message}</p>{back}</main>
  const info = readiness || paper
  const monitor = info.webcam_monitoring && (readiness || seconds > 0) && (readiness || paper.status === 'ACTIVE')
    ? <Monitor key="webcam" exam={exam} attempt={paper?.id} serverTime={paper?.server_time}
      start={view.start} busy={view.busy} /> : null
  if (readiness) return <main className="taking">
    <h1>{info.title}</h1>
    <p>Webcam check &middot; Your attempt timer starts only after you confirm.
      The scheduled closing time still applies.</p>
    <p>Keep one face in view. Face count and head position are processed locally.
      Only observations and technical interruptions are reported. No audio or video is recorded.</p>
    {monitor}
    {message && <p role="alert">{message}</p>}
    {back}
  </main>
  if (paper.status !== 'ACTIVE') return <main className="taking">
    <h1>{paper.title}</h1>
    <h2>{paper.status === 'EXPIRED' ? 'Time Expired' : 'Examination submitted'}</h2>
    <p>Attempt closed at {new Date(paper.submitted_at).toLocaleString()}. Only saved responses were recorded.</p>
    <p>Results are awaiting examiner review and publication.</p>{back}
  </main>
  const { items, current } = paper
  const item = items[current]
  const multiple = item.kind === 'MULTIPLE'
  const answered = items.filter(q => q.selected.length).length
  function select(id) {
    const selected = item.selected.includes(id) ? item.selected.filter(x => x !== id) : [...item.selected, id]
    visit(current, { selected: multiple ? selected : [id] })
  }
  return <main className="taking">
    <header><h1>{paper.title}</h1>
      <strong className={seconds <= 300 ? 'urgent' : ''}>
        {seconds <= 60 ? 'Final minute! ' : seconds <= 300 ? 'Five minutes or less. ' : ''}
        {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')} remaining
      </strong>
    </header>
    {monitor}
    {!paper.auto_submit && seconds > 0 && seconds <= 300 && !confirming &&
      <p className="urgent">Submit manually before time runs out. <button onClick={() => review(true)}>Review submission</button></p>}
    <p role="status">{conflict ? 'Another request changed this attempt. Local changes cannot be saved safely.' : message}
      {!!pending && !conflict && !message.includes('failed') && ' Unsaved changes pending.'}
      {(conflict || message.includes('failed')) && <button onClick={retry}>
        {conflict ? 'Discard local changes and reload' : 'Retry'}</button>}</p>
    {!seconds ? <p>Time is up. Checking submission with the server...</p> :
      confirming ? <section>
        <h2>Confirm submission</h2>
        <p>{items.length} total &middot; {answered} answered &middot; {items.length - answered} unanswered
          &middot; {items.filter(q => q.marked).length} marked for review</p>
        <p>Submission is final. You cannot change your answers afterwards.</p>
        <button disabled={submitting} onClick={() => review(false)}>Return to examination</button>
        <button className="primary" disabled={Boolean(pending || conflict || submitting)} onClick={submit}>
          {pending ? 'Waiting for saves' : 'Confirm submission'}</button>
      </section> : <div className="exam-grid">
        <section>
          <h2>Question {current + 1} of {items.length} &middot; {item.marks} marks</h2>
          <p className="prompt">{item.text}</p>
          <p>{multiple ? 'Select all that apply' : 'Select one answer'}</p>
          {item.options.map(o => <label key={o.id}>
            <input type={multiple ? 'checkbox' : 'radio'} name="answer" disabled={!!conflict}
              checked={item.selected.includes(o.id)} onChange={() => select(o.id)} /> {o.text}
          </label>)}
          <button onClick={() => visit(current, { selected: [] })}>Clear Response</button>
          <button aria-pressed={item.marked} onClick={() => visit(current, { marked: !item.marked })}>
            {item.marked ? 'Remove review mark' : 'Mark for Review'}</button>
          <hr />
          <button disabled={!current} onClick={() => visit(current - 1)}>Previous</button>
          <button disabled={current === items.length - 1} onClick={() => visit(current + 1)}>Next</button>
          <button className="primary" onClick={() => current + 1 < items.length ? visit(current + 1) : review(true)}>
            {current + 1 < items.length ? 'Save and Next' : 'Review submission'}</button>
        </section>
        <aside>
          <h2>Questions</h2>
          <p>{answered} answered / {items.length - answered} unanswered</p>
          {items.map((q, i) => {
            const status = q.selected.length ? 'answered' : q.visited ? 'visited' : 'unvisited'
            return <button key={q.id} className={status} aria-current={i === current}
              title={status + (q.marked ? ', marked for review' : '')} onClick={() => visit(i)}>
              {i + 1}{q.marked && ' *'}</button>
          })}
          <p>Green = answered<br />Amber = visited, unanswered<br />White = unvisited<br />* Marked for review</p>
          <button className="primary" onClick={() => review(true)}>Submit Examination</button>
        </aside>
      </div>}
  </main>
}
