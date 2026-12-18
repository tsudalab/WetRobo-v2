# Direction alignment API

## Cap-face measurement and correction

```python
from face_alignment import HubAlignmentAdapter, align_face_to_fingers

adapter = HubAlignmentAdapter(hub_root, arm_name, calibrated_camera,
                              cameras=live_cameras)
report = align_face_to_fingers(adapter, select_landmarks, new_output_directory,
                               execute=False)  # preview; no lease or motion
```

`select_landmarks(views, image_path, phase)` receives the full multicamera report,
the selected camera's **raw** image and `before`/`after`. It must inspect the images,
identify the same target and corresponding actual tips, and return the selection
schema below. Replace it with your reviewer or detector; automatic cap detection
is not implemented. With `execute=True`, review the free rotation region and empty
gripper in this callback before returning. The adapter uses the caller's existing
lease and public `roll_tool_continuous`; it never acquires/reset-homes an arm.

For circular caps, selection fields are `schema_version=1`, `image_sha256`,
`image_size_px`, `coordinate_space`, `reference_line` (two points on the requested
cap-face direction), `finger_points` (matching actual distal landmarks),
`target_id`, `face_landmark`, `finger_landmark`, `provenance`. Hash/dimensions must
belong to that exact image. Legacy `face_corners` selections still work; the two
reference representations are mutually exclusive. A cap face defines a plane:
the two-point annotation records the reviewed projected direction in that plane,
not its full 3D normal. Depth/another view is needed to establish spatial alignment.

`measure_face_alignment(image, selection, output, tolerance_deg=None)` is available
separately without a robot. Its CLI takes `--image`, `--selection`, `--output` and
optional `--tolerance-deg`. It saves original bytes, full/detail SVG and JSON angle.

`rank_roll_candidates` calls `predicted_image_error` below. Candidate angles come
from runtime public command ranges and camera projection, anchored to observed
finger direction. No historical poses, pixels or limits are defaults. Both line
directions are considered modulo 180 degrees. `sample_step_deg` controls numerical
search resolution, not motion increments. `direction=-1` or `+1` can select a
reviewed direction when the other direction previously stalled; record the reason.
Prediction uses an accepted camera transform; unregistered RealSense can still
be included among review views without inventing robot extrinsics.

The returned report contains `before`, `prediction`, `selected`, `native_preview`,
and, when executed, `motion`, `after`, both multicamera reports and angle improvement.
`projected_parallel_within_tolerance` is optional, image-only and based on the
caller's stated tolerance; it is not a general grasp-ready verdict. A native
failure remains `motion_incomplete`, even if the subsequent image appears parallel.
The same target identity and new-image landmarks are required for comparison.
Failures persist their evidence and do not dispatch an automatic retry.

The caller owns any subsequent approach. For labowner's current task, use short
reviewed final descents and combine confirmed empty intermediate travel. Review
both fingers against opposite target sides before closing.

For an agent-operated CLI, `scripts/run_face_alignment.py` accepts `--hub-root`,
`--arm`, `--camera`, `--cameras` and `--output`. It captures, prints the exact-image
request and waits for `before_selection.json` in its output directory. The caller
reviews the published views and supplies that selection. With `--execute`, it
also requests `after_selection.json` after the public move. These are observation
inputs from the agent, not extra human permission prompts. The default previews
without moving. Stop the process if no reliable landmarks can be selected.

On 2026-10-24, a motion-free live run captured head/side/RealSense and exercised
the runtime projection/range APIs. Approximate manually selected head landmarks
initially reported 33.27 degrees. Magnified review showed unequal pad landmark
levels, so that selection was superseded: corresponding distal edge landmarks
give about 19.95 degrees, still with several-pixel uncertainty. Neither is a
qualified 3D alignment measurement. Negative-roll-only search (chosen because positive travel
previously stalled) selected zero as the best candidate, so no improving correction
was found in that search and no native move was attempted. Evidence:
`microscope/microscope_to_table_20261024/cap366_api_preview/report.json`.
The selection correction is retained in that run's `landmark_review.md` and
`final_overlay/`. This demonstrates why annotations must be reviewed before motion.
This validates integration with real observations, not a successful realignment.
36 offline tests passed, including interruption recapture, stale selections,
different-target comparison, reversal symmetry and the original geometry suite.

## Lower geometry APIs

Import `scripts/direction_alignment.py` using ordinary Python import mechanisms.
It uses only the Python standard library and issues no hardware commands.

`predicted_image_error(reference_line, observed_finger_line, modeled_start_line,
modeled_candidate_line)` takes four pairs of x,y points in the same display-image
convention. It adds the modeled angular change to the observed finger direction,
then returns its signed difference from the reference, modulo 180 degrees.
The model lines must come from current geometry and the accepted camera projection.

`choose_pointing_candidate(candidates, *, down_axis, max_tilt_deg,
max_jaw_drift_m, tolerance_deg)` accepts runtime predictions. Each item contains:

```json
{
  "id": "candidate-identifier",
  "tool_axis": [0, 0, -1],
  "predicted_image_error_deg": 2.5,
  "jaw_drift_m": 0.001,
  "pose_prediction_ok": true,
  "joint_limits_ok": true
}
```

These values only illustrate the schema. In particular, robot down is read from
the runtime frame; it is not necessarily negative z. Geometry flags must come from
the real public predictor and verified runtime joint bounds. The result selects
an id, not a joint target. The caller retains the corresponding checked flange
goal and axis, refreshes evidence and runs native path checks before dispatch.

The CLI accepts a JSON object containing the five keyword arguments and candidates:

```bash
python scripts/direction_alignment.py --input current_candidates.json --output new_selection.json
```

The output reports `motion_authorized=false` and `alignment_verified=false`.
An image-angle tolerance is a ranking preference, not an automatic physical
success criterion. Output files are not overwritten. If no candidates meet the
pose/bounds/tilt/drift constraints, `selected` is null; do not relax those inputs
just to manufacture a selected candidate.
# Cap-front criterion in the grasp flow

The 2026-10-24 cap clarification concerns the physical front plane and finger
line. The operator subsequently accepted approximate visual alignment. Call
`grasp_from_above(..., face_camera=..., face_tolerance_deg=..., review_face=...)`
or `TopGrasp` with those arguments. Its mandatory internal check uses
`align_face_to_fingers(..., measure_only=True)` and imports the existing depth
plane estimator. `face_polygon` selects the front disk interior; `finger_points`
contains corresponding visible tips or null. Store target identity, exact image
hash/dimensions and provenance in every selection. All measurements and images
are returned inside the grasp receipt. No separate alignment call is required.
Include `approximately_parallel` and `parallelism_evidence` in the exact-image
selection. This current visual review determines orientation acceptance; the
optional numerical tolerance is reporting only. Missing depth does not invalidate
a positive review when both actual fingertips are visible.

`correct_face(result)` is an optional caller-supplied public-motion correction
at the pre-descent review; the next loop always remeasures. At the pre-close
review it is not called, because motion would invalidate the contact review.
The current implementation does not autonomously detect cap faces or fingertips.

`detail_box` and `detail_scale` on the alignment composition reuse
`audit_calibration_depth.pixel_zoom` on each exact captured image. The
`face_detail_box` and `face_detail_scale` grasp arguments forward them internally.
`rotate_to_reveal(adapter, output, angle_deg)` preserves before/native/after
receipts while the caller monitors and stops via the hub. It does not detect
visibility or automatically resume after a stop.
