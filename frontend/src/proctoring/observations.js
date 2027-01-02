export const limits = {
  sample: 250, maxGap: 1500, cooldown: 10000, checkpoint: 10000,
  NO_FACE: 4000, MULTIPLE: 2000, DEVIATION: 4000,
  yaw: 30, pitch: 25, turnWindow: 20000,
}

export function observations(send) {
  let current, last, turns = [], armed = false, centered = 0
  const cooldown = new Map()
  function report(end) {
    current.sent = end
    send({ ...current.event, ended_at: new Date(end).toISOString() })
  }
  function finish() {
    if (current?.sent) {
      if (last > current.sent) report(last)
      cooldown.set(current.kind, last + limits.cooldown)
    }
    current = null
  }
  function condition(kind, metadata, time) {
    if (current?.kind !== kind) {
      if (['CAMERA', 'MODEL'].includes(current?.kind)) last = time
      finish()
    }
    last = time
    if (!kind || time < cooldown.get(kind)) return
    current ??= { kind, start: time, count: 0 }
    current.count++
    if (current.sent) {
      if (time - current.sent >= limits.checkpoint) report(time)
      return
    }
    if (kind === 'DEVIATION' && current.count === 3 && armed) {
      armed = false
      if (time < cooldown.get('REPEATED')) return
      turns = turns.filter(t => time - t <= limits.turnWindow)
      turns.push(time)
      if (turns.length === 3) {
        send({ kind: 'REPEATED', client_id: crypto.randomUUID(), metadata: { turns: 3 },
          started_at: new Date(turns[0]).toISOString(), ended_at: new Date(time).toISOString() })
        cooldown.set('REPEATED', time + limits.cooldown)
        turns = []
      }
    }
    if (limits[kind] && (time - current.start < limits[kind] || current.count < 3)) return
    current.event = { kind, metadata, client_id: crypto.randomUUID(),
      started_at: new Date(current.start).toISOString() }
    report(time)
  }
  function sample({ faces, pose }, time) {
    if (time - last > limits.maxGap && !['CAMERA', 'MODEL'].includes(current?.kind)) {
      finish()
      armed = false
      centered = 0
      turns = []
    }
    if (faces !== 1 || !pose) {
      armed = false
      centered = 0
      turns = []
      condition(faces === 0 ? 'NO_FACE' : faces > 1 ? 'MULTIPLE' : null, { faces }, time)
    } else {
      const yaw = Math.abs(pose.yaw), pitch = Math.abs(pose.pitch)
      centered = yaw <= 18 && pitch <= 15 ? centered + 1 : 0
      if (centered >= 3) armed = true
      condition(yaw >= limits.yaw || pitch >= limits.pitch ? 'DEVIATION' : null, pose, time)
    }
    return current?.sent ? current.kind : null
  }
  function failure(kind, time) {
    turns = []
    centered = 0
    armed = false
    condition(kind, {}, time)
  }
  return { sample, failure, finish }
}
