# Capture and triangulate a reviewed landmark

`capture_views.py::capture_and_triangulate` imports the existing
`hub.multiview.snapshot_all` through `capture_views`, then imports
`triangulate_reviewed_point`. The lower triangulator accepts `capture_report`
and loads the exact saved RGB/depth pairs and intrinsics. No second capture or
copied triangulation algorithm is involved. Both stages remain independently
callable; the original capture and triangulation CLIs remain available.

```sh
python experiments/molmo_er_grasp/capture_views.py \
  --hub-root HUB_ROOT --arm ARM \
  --output NEW_CAPTURE_DIRECTORY --selections CURRENT_POINTS.json \
  --measurement-output NEW_MEASUREMENT_DIRECTORY
```

Omit `--measurement-output` to use `NEW_CAPTURE_DIRECTORY/measurement`.
The unchanged selection schema is
`{"cameras":{"CAMERA":{"point":[NORMALIZED_U,NORMALIZED_V],"review":"current landmark evidence"},...}}`.
At least two accepted calibrated camera views must refer to the same visible
landmark. Capture includes all runtime live cameras and current arm/aperture
state. The result does not classify grasp, contact, object identity or support.
Inspect the marked images before using `usable_candidate`; consistent rays alone
cannot establish that corresponding points belong to the intended object.

`composition.json` contains both stage verdicts/reports, measured point and ray
residuals, image paths and capture URLs, timing, and error details. Capture
evidence survives a measurement failure. Existing outputs are never overwritten.
Named thresholds are `ray_tolerance_m` (default 5 mm, maximum 10 mm),
`max_frame_age_s` (5 seconds for this composition), `max_frame_span_s` (0.5 seconds),
and `max_condition_number` (100). The arm must be stationary during capture.
Metadata mismatches, expired frames, missing selected views and refused camera
transforms fail measurement. Nothing moves or changes camera calibration.

Validation on 2026-10-24: eight hardware-free tests cover exact-frame handoff
without recapture, inconsistent landmarks, moving arm, stale frames, refused
calibration, output reuse, metadata mismatch and configurable thresholds. The
related move-composition suites bring the passing total to 38.

Actual integrated trial `experiments/microscope_to_table_20261024/composed73`
finished in 2.4595 seconds. Captured head/side timestamps are 1792775355.7542286
and 1792775355.6525035; the triangulation rows use those same timestamps. Both
marked images were inspected at the same small flask's pink cap. Ray distance
is 1.2606 mm per camera and condition number is 2.4378. The camera transforms
were unchanged and no arm motion occurred. This proves the combined measurement
was exercised with actual camera evidence; it does not certify absolute metric
accuracy, grasp/placement, or a 10-second flask transfer.
