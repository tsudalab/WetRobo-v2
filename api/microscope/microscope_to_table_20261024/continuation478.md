# Continuation after withdrawal478, 2026-10-24

The flask microscope/table ten-second-per-direction goal is still active and
unachieved. No held payload. Large clear pink-cap flask remains on table,
displaced from earlier attempts; small flask and upright medium bottle remain.
Current arm is holding at the elevated inward withdrawal478 pose with empty
closed gripper (ratio0.0014). Wrist was changed by align474 and is near-0.935rad.
Use runtime state and fresh imagery, never replay these poses. No process or
motion is pending, and no stop was issued during this continuation. Own lease
was renewed by the public adapters; check current ownership before moving.

## API changes and evidence

`reviewed_vertical_move.py` now composes optional search/current capture and
current-relative waypoint motion by importing `capture_views` and
`move_capture_and_mark_event`. It also resumes an actual previous event review
before the next new attempt, using `previous_event_output/previous_event_review`.
No prior movement arguments enter that resume. Use this entry next time, not
separate event-review and motion commands. `event_reviewer` can be forwarded for
post-capture Python review; no future review is inferred.88 offline tests pass.

Physical step evidence: point468 empty withdrawal/down-pointing residual1.678mm,
full chain12.059s; withdraw478 prior-review/current-capture/withdrawal residual
2.809mm, full chain11.553s (lower move/capture9.187s). Actual all-camera views
confirm clear empty fingers above supported flask. These are successful workflow
steps, not ten-second transfers. Exact image URLs live in their report.json.

## Grasp failures: do not repeat these interpretations

- Close462 stopped45.8mm open, but lift463 collapsed to empty0.0014 and left the
  flask on the table. Aperture stop alone was not attachment. `missed_grasp`
  event recorded; an initial invalid kind `slip` was corrected to the native kind.
- Approach466,469 and align470/depth471 repeatedly displaced the target without
  native load faults. Endpoint residuals included8.21,7.45,20.46,18.23mm. Some
  captures were not stationary. Repeating vertical corrections was ineffective;
  load unloading and target motion are evidence, not confirmed desired contact.
- Head finger direction appeared near the cap-to-body axis, suggesting wrong
  closing direction. Exact-image existing face-alignment API align474 selected
  +69deg roll; native continuous API achieved55.756deg and stopped near-0.935rad,
  remaining13.244deg. Prior runtime notes describe the same positive plateau.
  Do not blindly repeat that endpoint or claim a physically measured hard limit.
- After roll, rear head fingertip was hidden. The saved after-selection explicitly
  contains no finger points; numerical alignment is **unverified**. Do not use
  the two visible edges of one foreground finger as two fingertip landmarks.
- Approach475 reached1.306mm flange residual with no obvious target displacement.
  Its side projection looked like opposing contact, but close476 went straight
  to empty0.0014. That opposing-depth interpretation was wrong. `missed_grasp`
  recorded immediately after reviewing final state. No lift was attempted.
- Empty477 provides a clear closed-tip reference relative to the supported cap;
  closed tip and cap are offset in RealSense, despite apparent side overlap.
  A next strategy should establish actual depth/centering rather than inherit
  the mistaken side-contact interpretation. Earlier global cap triangulation
  missed25.5mm and head depth sampled table-through/background. Calibration
  registration passed for head/side; those small-feature measurements do not
  justify rewriting extrinsics.

Local calibration457 dense-feature refit had held-out1.959px error, but probe458
post-motion frozen prediction was2.173px (>existing2px criterion). Automatic
reference refresh reuses empirical_motion APIs with fixed fit and original
holdout provenance; it was tested offline but **not promoted** as successful
precise image positioning. Changes remain in probe_image_goal.py and its test.

Latest verified condition: withdraw478 all-view snapshot, empty closed fingers
clear, target still independently table-supported. Do not report task success.
