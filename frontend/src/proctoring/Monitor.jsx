import { useEffect, useRef, useState } from 'react'
import { camera } from './camera'
import { delivery } from './delivery'

export default function Monitor({ exam, attempt, serverTime, start, busy }) {
  const video = useRef(null)
  const device = useRef(null)
  const logger = useRef(null)
  const [state, update] = useState({})
  const [pending, setPending] = useState(false)
  useEffect(() => {
    if (!attempt) return
    const log = delivery(exam, attempt, serverTime, setPending)
    logger.current = log
    return () => {
      logger.current = null
      log.close()
    }
  }, [exam, attempt, serverTime])
  useEffect(() => {
    const controller = camera(video.current, update, logger)
    device.current = controller
    return controller.close
  }, [])
  return <div className="webcam">
    <video ref={video} muted autoPlay playsInline aria-label="Live webcam preview" />
    <div role="status">
      <strong>Camera {state.connected ? 'connected' : state.error ? 'offline' : 'connecting'}</strong>
      <div>{state.face || 'Face check pending'}</div>
      {state.error ? <>
        <div className="urgent">Monitoring interrupted. {state.error} {attempt && 'Your timer continues.'}</div>
        <button onClick={() => device.current.connect()}>Retry camera</button>
      </> : <div>{!attempt && state.ready ? 'Ready to start' : state.status}</div>}
      {pending && <div>Monitoring reports pending. Retrying automatically.</div>}
    </div>
    {!attempt && <button className="primary" disabled={busy || !state.ready}
      onClick={() => { if (device.current.ready()) start() }}>{busy ? 'Starting...' : 'Confirm start'}</button>}
  </div>
}
