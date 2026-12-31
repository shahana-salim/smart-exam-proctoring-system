import { useEffect, useState } from 'react'
import Home from './pages/Home'
import Login from './pages/Login'
import AdminDashboard from './pages/dashboards/AdminDashboard'
import ExaminerDashboard from './pages/dashboards/ExaminerDashboard'
import CandidateDashboard from './pages/dashboards/CandidateDashboard'
import { api, logout } from './api'
import './App.css'

const dashboards = { ADMIN: AdminDashboard, EXAMINER: ExaminerDashboard, CANDIDATE: CandidateDashboard }

export default function App() {
  const taking = /^#exam-\d+$/.test(location.hash)
  const [role, setRole] = useState(taking ? 'CANDIDATE' : null)
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(taking)

  useEffect(() => {
    if (!loading) return
    const controller = new AbortController()
    const { signal } = controller
    api('auth/profile/', { signal })
      .then(profile => {
        if (!signal.aborted && profile.role === role) setUser(profile)
      })
      .catch(error => {
        if (!signal.aborted && error.status === 401) logout()
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [loading, role])

  function home() {
    history.replaceState(null, "", location.pathname)
    setRole(null)
    setUser(null)
    window.scrollTo(0, 0)
  }

  if (!role) return <Home onLogin={selection => {
    window.scrollTo(0, 0)
    setRole(selection)
    setLoading(Boolean(localStorage.getItem('access')))
  }} />
  if (loading) return <p role="status">Opening your dashboard...</p>
  if (user) {
    const Dashboard = dashboards[user.role]
    return <Dashboard user={user} onLogout={() => { logout(); home() }} />
  }
  return <>
    <button className="back" onClick={home}>&larr; Home</button>
    <Login role={role} onLoginSuccess={() => setLoading(true)} />
  </>
}
