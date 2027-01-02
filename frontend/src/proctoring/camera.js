import { limits } from './observations'

const errors = {
  NotAllowedError: 'Camera permission denied. Allow camera access in site settings, then retry.',
  NotFoundError: 'No camera found. Connect a webcam and retry.',
  NotReadableError: 'Camera unavailable. Close other camera apps and retry.',
}
const modelError = 'Face model could not load or stopped responding. Retry in an up-to-date browser with WebGL enabled.'
const cameraError = 'Camera interrupted. Check your connection and retry.'

export function camera(video, update, logger) {
  let dispose, failure, lastGood = 0, streak = 0
  function stop() {
    dispose?.()
    streak = 0
  }
  async function connect() {
    stop()
    let stream, worker, timer, permissionTimeout, stopped = false, busy = false
    let frameTime = -1, lastFrame, lastResult, mutedSince
    const release = media => media?.getTracks().forEach(track => track.stop())
    dispose = () => {
      stopped = true
      clearInterval(timer)
      clearTimeout(permissionTimeout)
      worker?.terminate()
      release(stream)
      video.srcObject = null
    }
    function fail(kind, error) {
      if (stopped) return
      stop()
      failure = kind
      logger.current?.failure(kind)
      update({ error })
    }
    update({ status: 'Requesting camera access' })
    if (!navigator.mediaDevices?.getUserMedia) {
      return fail('CAMERA', 'Camera unavailable. Use HTTPS or localhost in a supported browser.')
    }
    try {
      permissionTimeout = setTimeout(() => fail('CAMERA',
        'Camera request timed out. Check browser permissions and retry.'), 30000)
      stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 15 } }, audio: false,
      })
      clearTimeout(permissionTimeout)
      if (stopped) return release(stream)
      const [track] = stream.getVideoTracks()
      track.onended = () => fail('CAMERA', cameraError)
      track.onmute = () => { mutedSince = performance.now(); streak = 0 }
      track.onunmute = () => { mutedSince = undefined }
      video.srcObject = stream
      update({ connected: true, status: 'Loading face model' })
      video.play().catch(() => fail('CAMERA', cameraError))
      lastFrame = lastResult = performance.now()
      let ready = false
      worker = new Worker(import.meta.env.BASE_URL + 'landmarks.js')
      worker.onerror = () => fail('MODEL', modelError)
      worker.onmessage = ({ data }) => {
        if (stopped) return
        if (data.failed) return fail('MODEL', modelError)
        lastResult = performance.now()
        if (data.ready) {
          ready = true
          return
        }
        busy = false
        if (track.muted || track.readyState !== 'live') return
        failure = null
        const warning = logger.current?.sample(data)
        streak = data.faces === 1 ? (lastResult - lastGood < limits.maxGap ? streak + 1 : 1) : 0
        lastGood = lastResult
        update({ connected: true, ready: streak >= 3, status: logger.current ? 'Monitoring active' : 'Checking readiness',
          face: data.faces === 0 ? 'No face detected. Check lighting and framing.' :
            data.faces > 1 ? 'Multiple faces detected. Keep only yourself in view.' :
            warning === 'DEVIATION' ? 'One face. Please face the screen.' :
            data.pose ? 'One face detected' : 'One face detected. Head position uncertain.' })
      }
      worker.postMessage({})
      timer = setInterval(async () => {
        const time = performance.now()
        if (track.readyState !== 'live' || time - mutedSince > 2000) return fail('CAMERA', cameraError)
        const fresh = video.readyState >= 2 && !track.muted && video.currentTime !== frameTime
        if (fresh && !busy) lastFrame = time
        if (!busy && time - lastFrame > 5000) return fail('CAMERA', cameraError)
        if (time - lastResult > (ready ? 8000 : 30000)) return fail('MODEL', modelError)
        if (!ready || busy || !fresh) return
        busy = true
        frameTime = video.currentTime
        try {
          const frame = await createImageBitmap(video)
          if (stopped) return frame.close()
          worker.postMessage({ frame, time }, [frame])
        } catch { fail('CAMERA', cameraError) }
      }, limits.sample)
    } catch (err) {
      if (stream) fail('MODEL', modelError)
      else fail('CAMERA', errors[err.name] || cameraError)
    }
  }
  const heartbeat = setInterval(() => {
    if (failure) logger.current?.failure(failure)
  }, 1000)
  const hide = () => { stop(); logger.current?.finish() }
  const show = event => { if (event.persisted) location.reload() }
  window.addEventListener('pagehide', hide)
  window.addEventListener('pageshow', show)
  const opening = setTimeout(connect, 0)
  return {
    connect,
    ready: () => streak >= 3 && performance.now() - lastGood < limits.maxGap &&
      video.srcObject?.getVideoTracks()[0]?.readyState === 'live',
    close() {
      stop()
      clearTimeout(opening)
      clearInterval(heartbeat)
      window.removeEventListener('pagehide', hide)
      window.removeEventListener('pageshow', show)
    },
  }
}
