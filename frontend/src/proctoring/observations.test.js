import test from 'node:test'
import assert from 'node:assert/strict'
import { observations } from './observations.js'

function scenario() {
  const events = []
  const tracker = observations(event => events.push(event))
  let time = 100000
  function frames(count, yaw = 0, faces = 1) {
    for (let i = 0; i < count; i++) {
      tracker.sample({ faces, pose: yaw == null ? null : { yaw, pitch: 0 } }, time)
      time += 250
    }
  }
  return { events, tracker, frames }
}

test('three excursions with centered returns, ignoring jitter and uncertain poses', () => {
  const { frames, events } = scenario()
  frames(6)
  frames(2, 40)
  frames(4, null)
  for (let i = 0; i < 3; i++) {
    frames(4)
    frames(4, i % 2 ? -35 : 35)
  }
  assert.deepEqual(events.map(e => e.kind), ['REPEATED'])
})

test('sustained deviation checkpoints use one ID, short recurrences suppressed', () => {
  const { frames, events } = scenario()
  frames(16, 36)
  assert.equal(events.length, 0)
  frames(50, 36)
  frames(4)
  frames(20, 36)
  assert.deepEqual(events.map(e => e.kind), ['DEVIATION', 'DEVIATION', 'DEVIATION'])
  assert.equal(new Set(events.map(e => e.client_id)).size, 1)
})

test('brief face loss and uncertain pose never qualify', () => {
  const { frames, events } = scenario()
  frames(16, null, 0)
  frames(8, null, 2)
  frames(32, null)
  assert.equal(events.length, 0)
  frames(17, null, 0)
  frames(9, null, 2)
  assert.deepEqual(events.map(e => e.kind), ['NO_FACE', 'MULTIPLE'])
})
