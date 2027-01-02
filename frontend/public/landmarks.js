// Classic worker so the MediaPipe WASM loader can use importScripts.
let detector
self.onmessage = async ({ data }) => {
  try {
    if (!data.frame) {
      const { FaceLandmarker, FilesetResolver } = await import('./vision/vision_bundle.mjs')
      detector = await FaceLandmarker.createFromOptions(
        await FilesetResolver.forVisionTasks(new URL('./vision', self.location.href).href), {
          baseOptions: { modelAssetPath: new URL('./face_landmarker.task', self.location.href).href },
          runningMode: 'VIDEO', numFaces: 2, outputFacialTransformationMatrixes: true,
          minFaceDetectionConfidence: 0.6, minFacePresenceConfidence: 0.6, minTrackingConfidence: 0.6,
        })
      self.postMessage({ ready: true })
      return
    }
    const result = detector.detectForVideo(data.frame, data.time)
    const faces = result.faceLandmarks.length
    const m = result.facialTransformationMatrixes[0]?.data
    let pose = null
    if (faces === 1 && m?.length === 16) {
      // Third column of the canonical-to-camera transform is the face normal.
      const [x, y, z] = m.slice(8, 11)
      const yaw = Math.atan2(x, z) * 180 / Math.PI
      const pitch = Math.atan2(y, Math.hypot(x, z)) * 180 / Math.PI
      if (Math.abs(yaw) <= 75 && Math.abs(pitch) <= 60) {
        pose = { yaw: Math.round(yaw), pitch: Math.round(pitch) }
      }
    }
    self.postMessage({ faces, pose })
  } catch {
    self.postMessage({ failed: true })
  } finally {
    data.frame?.close()
  }
}
