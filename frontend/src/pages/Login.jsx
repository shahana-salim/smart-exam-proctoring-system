import { useState } from 'react'
import { api } from '../api'

const labels = { ADMIN: 'Administrator', EXAMINER: 'Examiner', CANDIDATE: 'Candidate' }

export default function Login({ role, onLoginSuccess }) {
  const [change, setChange] = useState(false)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const form = event.currentTarget
    const { username, password, replacement, confirm } = Object.fromEntries(new FormData(form))
    if (change && replacement !== confirm) return setMessage('New passwords do not match.')
    setBusy(true)
    setMessage('')
    try {
      const tokens = await api('auth/login/', {
        method: 'POST', publicRequest: true,
        data: { username, password, role, new_password: replacement },
      })
      if (!form.isConnected) return
      if (tokens.must_change_password) {
        setChange(true)
        return
      }
      localStorage.setItem('access', tokens.access)
      localStorage.setItem('refresh', tokens.refresh)
      onLoginSuccess()
    } catch (error) {
      setMessage(error.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-container">
      <form className="auth-card" onSubmit={submit}>
        <h1>{change ? 'Set your password' : labels[role] + ' Login'}</h1>
        <p>{change ? 'Replace your temporary password before opening your dashboard.' :
          'Use the credentials issued by the platform administrator.'}</p>
        <input name="username" placeholder="Username" aria-label="Username" autoComplete="username" readOnly={change} required />
        <input type="password" name="password" placeholder="Password" aria-label="Password" autoComplete="current-password" hidden={change} required />
        {change && <>
          <input type="password" name="replacement" placeholder="New password" aria-label="New password" autoComplete="new-password" minLength={8} required />
          <input type="password" name="confirm" placeholder="Confirm new password" aria-label="Confirm new password" autoComplete="new-password" required />
        </>}
        {message && <p className="message" role="alert">{message}</p>}
        <button disabled={busy}>{change ? 'Save and sign in' : 'Login'}</button>
      </form>
    </div>
  )
}
