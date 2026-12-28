import { useState } from 'react'
import { api } from '../api'
import './Home.css'

function Enquiry() {
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event) {
    event.preventDefault()
    const form = event.currentTarget
    setBusy(true)
    setStatus('')
    try {
      await api('enquiries/', {
        method: 'POST', publicRequest: true, data: Object.fromEntries(new FormData(form)),
      })
      form.reset()
      setStatus('Enquiry received. The platform administrator can now review your request.')
    } catch (error) {
      setStatus(error.message)
    } finally {
      setBusy(false)
    }
  }
  return <section id="enquire">
    <div>
      <small>FOR INSTITUTIONS</small>
      <h2>Planning an examination?</h2>
      <p>Tell us about your institution, expected candidate numbers and preferred dates.</p>
      <p>Please leave out passwords and individual student details.</p>
    </div>
    <form onSubmit={submit}>
      <label>Institution name<input name="institution_name" maxLength={180} required /></label>
      <label>Work email<input type="email" name="email" maxLength={254} required /></label>
      <label>Examination requirements<textarea name="message" rows={4} maxLength={1500} required /></label>
      <button disabled={busy}>Send enquiry &rarr;</button>
      {status && <p role="status">{status}</p>}
    </form>
  </section>
}

function Campus() {
  return <svg viewBox="0 0 440 340" aria-hidden="true">
    <circle cx="220" cy="168" r="155" fill="#caeae5"/>
    <circle cx="310" cy="85" r="46" fill="#ffc572"/>
    <path d="M18 280Q24 180 126 236T420 227V287H18" fill="#7ac6b6"/>
    {[62,378].map(x => <g key={x}>
      <ellipse cx={x} cy="207" rx="26" ry="60" fill="#16827b"/>
      <path d={`M${x} 280v-88m0 34l-12-14m12 29 13-15`} stroke="#103557" strokeWidth="4"/>
    </g>)}
    <path d="M220 115V34" stroke="#103557" strokeWidth="4"/>
    <path d="M222 34h52l-11 12 11 12h-52" fill="#087971"/>
    <path d="M103 151h234v129H103z" fill="#254667"/>
    <path d="M82 145L220 76l138 69v12H82z" fill="#103557"/>
    <path d="M110 141l110-54 110 54z" fill="#f8fbff"/>
    <circle cx="220" cy="121" r="14" fill="#087971"/>
    <path d="M220 112v10l6 3" stroke="white" fill="none" strokeWidth="3"/>
    {[106,156,206,256,306].map(x => <g key={x}>
      <rect x={x} y="158" width="28" height="111" fill="#f8fbff"/>
      <rect x={x+19} y="158" width="9" height="111" fill="#b5d5e3"/>
      <path d={`M${x-5} 159h38m-38 109h38`} stroke="#dfedf3" strokeWidth="10"/>
    </g>)}
    <path d="M93 277h254M79 288h282M66 299h308" stroke="#103557" strokeWidth="9"/>
    <path d="M18 305h404" stroke="#087971" strokeWidth="4" strokeLinecap="round"/>
  </svg>
}

export default function Home({ onLogin }) {
  return <div className="home">
    <header>
      <strong><span>SE</span> Smart Exam Proctoring</strong>
      <nav><a href="#features">Features</a><a href="#process">How it works</a><a href="#enquire">Enquiries</a></nav>
      <a className="primary" href="#login">Login &darr;</a>
    </header>
    <main>
      <div className="intro">
        <div>
          <small>INSTITUTIONAL EXAM SERVICES</small>
          <h1>One exam portal.<br/><em>Access by invitation.</em></h1>
          <p>Bring your institution, examiners and candidates together with centrally managed accounts and dedicated dashboards.</p>
          <a className="primary" href="#enquire">Make an institutional enquiry &rarr;</a>
        </div>
        <Campus />
      </div>
      <section id="login">
        <strong>Already have an account?</strong>
        <button onClick={() => onLogin('CANDIDATE')}>Candidate Login</button>
        <button onClick={() => onLogin('EXAMINER')}>Examiner Login</button>
        <button onClick={() => onLogin('ADMIN')}>Admin Login</button>
      </section>
      <section id="features">
        <small>PLATFORM FEATURES</small>
        <h2>Built around your institution</h2>
        <div className="steps">
          <article><h3>Institutional access</h3>Each examiner and candidate account belongs to a specific institution.</article>
          <article><h3>Private onboarding</h3>New users replace their temporary password before opening a dashboard.</article>
          <article><h3>Role-specific dashboards</h3>Examiners can plan their setup and candidates can work through a readiness checklist.</article>
        </div>
      </section>
      <section id="process">
        <h2>How it works</h2>
        <div className="steps">
          <article><small>01</small><h3>Send an enquiry</h3>Your institution shares its requirements with the platform administrator.</article>
          <article><small>02</small><h3>Arrange access</h3>The administrator verifies the request and sets up your institution and accounts.</article>
          <article><small>03</small><h3>Sign in</h3>Choose your role and use your issued credentials to get started.</article>
        </div>
      </section>
    </main>
    <footer><Enquiry /></footer>
  </div>
}
