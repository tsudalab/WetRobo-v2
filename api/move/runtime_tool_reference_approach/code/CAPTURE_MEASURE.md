# Capture, review and measure without moving

`reviewed_vertical_move.capture_and_measure` is the observation-only mode of the
existing motion composition. The reuse search found this module and TopGrasp;
this extension reuses its measurement API without starting a grasp or movement.

```sh
python3 experiments/cap_rotation/reviewed_vertical_move.py \
  --observe-only --review-event --hub-root /path/to/hub \
  --output /path/to/new-observation --arm arm1 \
  --cameras head side realsense --measurement-camera head \
  --measurement-window-px 0 --measurement-table-point 0.7 0.6
```

Select the camera and table point from the current scene; these example pixels
are not defaults or a reusable target. Optional `--find-api-query QUERY` and
`--find-api-limit N` search before capture. `--measurement-output` changes the
measurement destination. `--measurement-target-frame camera` allows measurements
without a camera-to-robot transform.

The command publishes `observation-review-request.json` with all actual image
links and waits for the agent's `observation-review.json`:

```json
{
  "event": {"views": "EXACT_SOURCE_FROM_REQUEST", "kind": null,
            "note": "What is visible in these images"},
  "points": {"selected_surface": [0.4, 0.5]}
}
```

Points are normalized raw-image coordinates. A value such as
`{"pixel": [0.4, 0.5], "height_m": 0.012}` explicitly requests a height-plane
hypothesis; it is not a measured object height. `--measurement-points FILE`
accepts an existing point selection instead of the review's points. The review
is the caller's image judgment, not a request for human permission.

The Python function accepts `selector(capture_result)` and
`reviewer(capture_result)` callbacks. It imports `capture_and_mark_event` and
`measure_scene`; those retain search, recording and geometry implementations.
Measurement uses the exact retained RGB-D exposure through the existing
`face_plane.load_observed_frame` loader, with no second camera capture. Lower
APIs remain callable; `measure_scene(observation=...)` explicitly means retained
image measurement. Its default without that argument still captures live.

`report.json` retains current arm/aperture, search/capture/event outcomes, selected
points, source exposure, measurement values, timings and image links. A measurement
error preserves the captured evidence. `status=measured` describes measurement
only; inspect `event_status` separately. Neither status establishes a grasp,
clearance, current freshness at a later motion, or transfer success.

Live validation on 2026-10-25: `body612_observe_measure` completed search, current
three-camera capture, actual no-event review and same-frame head measurement.
Captured and measured frame time both equal 1792862460.4833736; measurement took
0.367 s, and the whole call including agent review took 43.756 s. The cap sample
returned approximately table height (0.5 mm), so it must not be treated as a
reliable cap-surface height. Body height 12 mm remained an explicit hypothesis.
This is a working observation composition, not the ten-second transfer goal.
No promotion was requested.

Arm-free tests: `test_capture_and_measure.py` covers ordering, current-image
selection, retained exposure, failures, other arms/cameras and nonduplication.
`../bottle_to_front/test_measure_observation.py` verifies exact RGB-D identity and
no recapture. Both suites and related capture/measurement/motion regressions
passed (91 tests total).
