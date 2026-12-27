# Proctoring evaluation protocol

This is a planned comparison. No detection results are available yet.

Recruit consenting volunteers for mock exams. Include normal reading, looking down to calculate, repeated turns, a second person, absence, tab changes, focus loss, fullscreen exit, dim lighting, camera interruption and network loss. Record scripted start and end times independently of detector output. Have two reviewers resolve ambiguous labels before scoring. Label observable review-worthy behaviour, never guilt.

Replay identical timestamped signals through both methods. The baseline uses fixed single-signal thresholds and separate alerts. The proposed method uses pre-exam calibration, signal quality, temporal grouping and explained priority scores. Freeze thresholds and the review cutoff on development candidates. Keep evaluation candidates separate from tuning and feedback training. Allow only their pre-exam calibration data for personalisation.

Divide each session into consecutive 10-second windows. Mark a window positive when a labelled review interval overlaps it. Apply the same overlap rule to baseline alerts and proposed incidents above the cutoff. Count each window once. Report unavailable windows and coverage separately, including missed observations during technical outages. Report technical-only false alerts separately.

- False-positive rate = FP / (FP + TN)
- Accuracy = (TP + TN) / all scored windows
- Recall = TP / (TP + FN), to expose missed incidents
- Workload = review items per exam-hour and median timed review minutes per session. Counterbalance method order across reviewers and avoid showing a reviewer the same session twice.

Report raw counts, participant and session totals, paired differences and uncertainty by resampling candidates. Mark undefined ratios unavailable. Keep only consented incident evidence with a defined deletion date. Compare feedback-trained models separately on held-out candidates if labels become sufficient.
