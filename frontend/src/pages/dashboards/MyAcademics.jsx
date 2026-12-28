import { useEffect, useState } from 'react'
import { api } from '../../api'

export default function MyAcademics({ candidate }) {
  const [items, setItems] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    api('academics/me/', { signal: controller.signal }).then(setItems)
      .catch(err => { if (!controller.signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [])
  return <section aria-label={candidate ? 'Academic profile' : 'My Allocations'}>
    {candidate && <h2>Academic profile</h2>}
    {error ? <p role="alert">{error}</p> : !items ? <p>Loading academic details…</p> :
      !items.length ? <p>{candidate ? 'No current batch enrollment.' : 'No current teaching allocations.'}</p> :
        items.map((item, index) => <div key={index}>
          {!candidate && <h2>{item.subject_code} · {item.subject}</h2>}
          <dl>
            <dt>Institution</dt><dd>{item.institution}</dd>
            <dt>Department</dt><dd>{item.department}</dd>
            <dt>Programme</dt><dd>{item.programme}</dd>
            <dt>Batch</dt><dd>{item.batch}</dd>
            <dt>Current semester</dt><dd>{item.semester}</dd>
            {candidate ? <><dt>Roll number</dt><dd>{item.roll_number}</dd></> :
              <><dt>Enrolled candidates</dt><dd>{item.candidate_count}</dd></>}
          </dl>
        </div>)}
  </section>
}
