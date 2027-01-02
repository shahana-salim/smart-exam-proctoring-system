import { api } from '../api'
import { observations } from './observations'

export function delivery(exam, attempt, serverTime, onPending) {
  const key = 'webcam-events-' + attempt
  let queue = [], busy = false, retry, closed = false
  const offset = Date.parse(serverTime) - performance.now()
  const now = () => Math.floor(offset + performance.now())
  try {
    const saved = JSON.parse(sessionStorage.getItem(key))
    if (Array.isArray(saved)) queue = saved
  } catch { /* Storage may be disabled. */ }
  function persist() {
    try {
      if (queue.length) sessionStorage.setItem(key, JSON.stringify(queue))
      else sessionStorage.removeItem(key)
    } catch { /* Keep retrying from memory. */ }
  }
  async function flush() {
    if (busy || closed) return
    busy = true
    clearTimeout(retry)
    while (queue.length && !closed) {
      const data = queue[0]
      try {
        await api('assigned-examinations/' + exam + '/events/', {
          method: 'POST', data, signal: AbortSignal.timeout(7000),
        })
      } catch (error) {
        if (![400, 403, 404].includes(error.status)) {
          if (!closed) {
            onPending(true)
            retry = setTimeout(flush, 5000)
          }
          busy = false
          return
        }
      }
      if (closed) return
      if (queue[0] === data) queue.shift()
      persist()
    }
    busy = false
    if (!closed) onPending(false)
  }
  const tracker = observations(event => {
    const i = queue.findIndex(e => e.client_id === event.client_id)
    if (i < 0) queue.push(event)
    else queue[i] = event
    persist()
    if (!busy) flush()
  })
  window.addEventListener('attempt-submitting', tracker.finish)
  window.addEventListener('online', flush)
  if (queue.length) flush()
  return {
    sample: data => tracker.sample(data, now()),
    failure: kind => tracker.failure(kind, now()),
    finish: tracker.finish,
    close() {
      tracker.finish()
      closed = true
      clearTimeout(retry)
      window.removeEventListener('attempt-submitting', tracker.finish)
      window.removeEventListener('online', flush)
    },
  }
}
