# Stage 1 webcam monitoring

## Running the feature

Use the existing Django and Vite startup commands. On a fresh checkout, run
`python manage.py migrate` in backend and `npm ci` in frontend. Use localhost or HTTPS
with a current browser that supports workers, camera access, WebAssembly and WebGL 2.
Vite copies the pinned MediaPipe runtime from node_modules into the ignored public/vision
directory when starting or building. Deploy the entire dist folder including the model,
worker, .mjs file and WASM assets. Serve .wasm as application/wasm.

The model is Google's [Face Landmarker float16 version 1](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task).
Its SHA-256 is 64184E229B263107BC2B804C6625DB1341FF2BB731874B0BCC2FE6544E0BC9FF.
During an exam the browser loads all inference resources from the application origin.

## Detection and interpretation

The browser requests video only, ideally 640 by 480 at 15 fps. A dedicated worker processes
up to four frames per second, one at a time. It returns a face count capped at two and,
for a single face, rounded yaw and pitch estimated from the normal of the fitted canonical
face in the facial transformation matrix. Detection, presence and tracking thresholds are 0.6.
These cutoffs are not per-event probabilities. The task does not return a calibrated
event confidence, so confidence is left null. No video, audio, landmarks, identity
templates or images are saved or uploaded.

Fixed rules are in frontend/src/proctoring/observations.js. Keep corresponding server
checks in backend/proctoring/views.py and model settings in frontend/public/landmarks.js in sync.

| Condition | Rule and purpose |
| --- | --- |
| Start | Three consecutive single-face results with gaps below 1.5 seconds. The server starts the attempt only on confirmation. The scheduled closing time stays fixed. |
| No face | At least 4 seconds and three observations to filter brief occlusion. |
| Multiple faces | At least 2 seconds and three observations to filter passersby. Two means two or more. |
| Sustained deviation | Absolute yaw at least 30 degrees or absolute pitch at least 25 degrees for 4 seconds and at least three observations. |
| Repeated movement | Three distinct excursions in 20 seconds. Each requires three centered samples (absolute yaw at most 18 degrees and pitch at most 15) followed by at least three beyond a deviation threshold. This avoids counting a held pose repeatedly. |
| Uncertain pose | Ignore missing transforms and angles beyond 75 degrees yaw or 60 degrees pitch. Reset movement history on uncertainty, face loss, multiple faces or sample gaps over 1.5 seconds. |
| Technical interruption | Ended track, permission failure, 2 seconds muted, 5 seconds without advancing video, 30 seconds awaiting permission or model startup, or 8 seconds with a stalled detector. Retry leaves the timer running. |

The measurements depend on lighting, camera position, occlusion and normal reading movements.
They cannot establish attention, identity or misconduct. No rule changes marks or closes an attempt.

## Delivery and access

The candidate POST endpoint is `/api/assigned-examinations/{exam}/events/`.
Only assigned candidates with their own active, unexpired webcam-enabled attempt can write.
An observation is sent on qualification, updated at 10-second checkpoints and extended
to the last observed sample on resolution. The server derives technical classification and
duration, bounds timestamps to the attempt with 2 seconds of clock tolerance into the future,
validates type-specific fields and ignores stale retries. The same attempt and UUID identify
one row. Same-type overlaps and recurrences within 10 seconds are suppressed.
Time is anchored to the attempt response's server time and a monotonic browser clock.

The tab stores pending event metadata in sessionStorage and retries failures after 5 seconds
or on reconnection. Delivery is best effort. Outages through submission, background browser
throttling, abrupt closure or tampering can leave missing events or shortened durations.
The server cannot attest camera readiness or verify physical observations from client reports.
Only the owning examiner's existing evaluated attempt review returns the timeline.
Existing attempts from before the migration have no historical observations.

## Evaluation rehearsal

Use dedicated test accounts and a short test exam. Enable webcam monitoring before publishing.
Keep a second exam disabled for comparison.

1. As the candidate, choose Start Examination, read the notice and choose Check webcam.
   Deny access. Check that starting stays disabled and no attempt timer appears.
   Allow camera access in site settings and retry. Center one face, confirm start and check the timer.
2. Save an answer, navigate and refresh. Verify the answer, option order, remaining time
   and restored webcam preview. Check that switching to submission review keeps monitoring active.
3. Leave the frame for 6 seconds, then have a second consenting person join for 4 seconds.
   Return to a single face. Turn about 35 degrees for 6 seconds while keeping the face visible.
   After 10 seconds centered, make three distinct one-second turns, returning to center for
   a second between turns. Check these observations under the actual lighting before the demo.
4. Unplug the webcam or revoke access. Confirm a technical warning, a running timer
   and continued answer saving. Reconnect and retry. Briefly go offline and reconnect
   during an event before ending the attempt.
5. Submit manually and check the browser camera indicator. Repeat with a separate attempt
   allowed to expire. Verify that returning to either closed attempt leaves the camera off.
6. As the owning examiner, open Performance, then Review. Compare event counts, timing,
   durations and technical classifications with the rehearsal. Check the automatic score
   independently. Repeat with monitoring disabled and verify no camera access.

Automated checks use `python manage.py test` in backend and `node --test src/proctoring/observations.test.js`,
`npm run lint` and `npm run build` in frontend. The angle tests supply controlled
measurements. Physical webcam accuracy requires the rehearsal above.
