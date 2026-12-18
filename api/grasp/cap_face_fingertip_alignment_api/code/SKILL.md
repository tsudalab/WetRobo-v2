---
name: grasp-from-above
description: Compose fresh target localization, checked downward approach, independent measured pointing and per-finger image review, and guarded closure into one resumable top-grasp API.
---

# Grasp from above

## Search and grasp in one call

Pass `find_api_query` and optional `find_api_limit` to `TopGrasp`, or put
`--find-api-query QUERY --find-api-limit N` before the CLI subcommand. The existing
hub `apis.search` runs first; the existing current-state grasp action follows.
`receipt.json` contains `api_search`, its history, each grasp verdict and image
links. Search suggestions are never executed automatically. Catalog errors are
recorded without becoming an additional robot-motion gate. Existing lower APIs
remain callable independently. No run path, pose, angle or target is hardcoded.

The catalog search on 2026-10-24 found no existing find_api→TopGrasp composition;
this extends the existing grasp flow instead of introducing another grasp API.
Offline tests cover ordering, error recording and retaining the grasp verdict.
Promotion still requires a successful physical task through the composition.
For the reverse grasp→search chain, `--find-api-after-query QUERY` calls the same
catalog function after the action and appends its result to that same receipt.

## Mandatory cap-face parallelism, 2026-10-24

Labowner explicitly requested this as a required step inside the grasp flow.
The face is the cap's circular FRONT plane, as identified in the supplied photo.
The line connects corresponding actual distal finger landmarks. Review the
physical plane and line, not an arbitrary diameter drawn on the cap image.
Labowner clarified that approximate alignment is sufficient and accepted the
current orientation. Do not continue rotating merely to improve a numeric angle.

`TopGrasp` imports the existing alignment composition, which imports the existing
pixel-detail renderer and depth plane estimator. Before a final approach and
again before closure it captures current views, enlarges the requested detail,
obtains exact-image landmarks through `review_face`, and returns the plane fit,
tip depths, line/plane angle, verdict and image links inside `receipt.json`.
An unknown or negative visual review returns `needs_cap_face_alignment`; absent review
configuration returns `needs_cap_face_review`. Contact review remains separate.
This required task check is the operator's explicit instruction, not a new
universal robot restriction. No angular tolerance is silently assumed.

Supply `face_camera`, `review_face(views,image,phase)` and
optionally `face_detail_box`/`face_detail_scale` to `TopGrasp` or
`grasp_from_above`. The selector returns a hash-bound `face_polygon`, two
`finger_points` (null if hidden), target identity and landmark provenance. Include
`approximately_parallel` and concrete `parallelism_evidence` for the current
image. A positive review with both tips visible satisfies this orientation step,
even when depth is missing or a reported angle exceeds an optional
`face_tolerance_deg`. Numerical measurements remain in the report as supporting
evidence. This does not establish opposing pad contact or successful attachment.
`correct_face(result)` may perform a reviewed public correction and return true
to remeasure before descent. At closure, a correction requires a new contact
review; the flow never rotates and then closes using old contact evidence.
Final approach keeps the currently aligned tool-axis request instead of making
a new down/tilt search. A post-approach measurement still checks actual results.

The CLI's `--review-face` supplies this review boundary inside the same call.
Place `--face-camera`, `--face-tolerance-deg`, `--face-detail-box` and
`--review-face` before the existing `approach`, `review-current-pose` or `close`
subcommand. It emits `cap-face-request.json`; the reviewing caller inspects the
images and writes the specified selection file. This is an agent vision review,
not an extra request for operator permission. Nothing closes automatically
without the existing separate opposing-contact review.

Camera-frame plane/line comparison does not use robot extrinsics. Thus RealSense
depth can contribute even while its robot transform is refused; that transform
must not be used for reaching. The estimator reports mixed-depth/occlusion
limitations and never substitutes model fingertips. Plane-fit RMS is not an
angular accuracy certificate.

Live current-pose validation in `cap374_grasp_flow` measured 24.413° from 211
cap-front points after a stopped visibility rotation. It returned alignment
pending without descent or closure. The 5° trial reporting tolerance is not
physically qualified and is superseded as an acceptance gate by the operator's
approximate visual criterion. No successful grasp or promotion is claimed.

Subsequent live trial `cap381_approach` used the approximate criterion before
the final approach and again before closure. Both fingers were reviewed in
head/side/RealSense; closure stopped at aperture ratio 0.5257. `lift382` then
showed the same cap and whole flask lifting off the table; `carry383` showed
continued attachment after an 80 mm upward request. This verifies that grasp
continuation, not a completed microscope transfer or the ten-second target.
The later catalog-search extension still needs its own physical trial before
promotion of the final combined version.

Use `scripts/grasp_from_above.py::grasp_from_above` or `TopGrasp` for the composition of
`point-tool-down` and `review-grasp-contact`. Read the current workspace protocol
and perform its calibration readiness prerequisite first. Own lease, native
torque/tracking/workspace guards and an empty visually verified gripper apply.

```python
session = TopGrasp(hub_root=hub_root, arm=arm_name, camera=camera, run=new_run)
receipt = session.run(
    target_pixel=reviewed_raw_image_fraction,
    pad_below_top_m=reviewed_depth_hypothesis,
    target_review=scene_description,
    review_contact=visual_reviewer,  # receives the receipt and all image paths
)
```

The callback returns the interpretation schema documented by
`review-grasp-contact/scripts/contact_review.py`, plus a `views` mapping keyed by
every captured camera. Each entry contains `image_sha256`, a concrete `evidence`
description, and `consistent_with_cap_grasp`. Inspect every actual image;
the combined interpretation must also set `directly_above_target` only when the
views establish centering above the cap. Downward pointing alone is insufficient.
contradictory or unreviewed views prohibit closing. Omitting the callback returns
`needs_contact_review`; inspect the actual image and call `session.close(review)`.
Use `session.observe()` if that image has aged out while the pose is unchanged,
then review every new image. This boundary requires visual judgement, not user
permission on every invocation. Do not fill the review from the desired result.

If the open fingers already occupy a useful position after supported release,
`TopGrasp.review_current_pose(scene_review=..., pointing_tolerance_deg=...,
pointing_review=...)` starts a new attempt without arm motion. It captures all
selected/current live cameras and checks measured pointing, then requires the
same independent hash-bound per-finger review through `close()`. It does not
reuse an old successful grasp as proof of current centering or attachment.

`review-current-pose --current-views REPORT` can reuse the just-reviewed approach
snapshot. It requires all requested cameras, frames younger than120seconds,
unchanged joints within0.0015rad and aperture within0.002. It does not capture
again. The independent pointing and hash-bound per-finger gates remain required.

For repeated supported rotation, use `experiments/cap_rotation/grasp_turn_cycle.py`
to compose current-pose review, closure/capture and `supported_turn_cycle.py`.
Start with a session, `--current-views REPORT --scene-review ACTUAL_REVIEW`, and
the actual contact review. Arm/camera, contact labels and pointing policy come
from the session; `RUN/grasp` and downstream receipt handoffs are internal.
Alternatively provide an already reviewed `--grasp-run`. The result returns the actual
postclose snapshot as `needs_turn_review`; resume the same run with the actual
turn review. Grasp receipt and image paths are forwarded internally. A Python
reviewer callback may continue inside one call, but must inspect each new image.
Release and empty-move reviews resume this same entrypoint. Uncertain physical
dispatches retain intent and are never automatically repeated.

For the next empty reset/reach, `experiments/cap_rotation/find_and_prepare_grasp.py`
composes the hub's `find_object` masks with `prepare_next_grasp.py`. Its config
contains explicit `self_labels`; inspect every returned mask and the all-camera
snapshot, then resume with a review bound to `detection_report` and `views`.
There is no motion before that review, and a changed pose or expired image requires
fresh evidence. The single result retains detections, stage measurements and links.

Explicit local `jaw_offset_hypothesis_m` and `target_ray_tolerance_m` can carry
a reviewed image alignment correction and coarse triangulation uncertainty into
approach planning. Nondefault values require `alignment_review`; defaults are
zero offset and5mm ray residual, bounds40mm and10mm. These do not alter camera
calibration or replace actual final contact images. Refinement uses the selected
accepted candidate, including a within-cone fallback, rather than assuming the
first pure-down candidate was selected.

For an operator-reviewed route, `planning_margin_m` (CLI
`--planning-margin-m`) supplies the same positive planning buffer to native and
articulated geometry checks; omitted, it uses the hub default. Record the reason
in `target_review`. A buffer shortfall is a planning finding, not measured contact.
Labowner's policy257 asks for a small candidate set and prompt execution of the best
reviewed feasible step instead of searching indefinitely for a perfect route.
Review exact obstacle identity and the articulated sweep before selecting a
smaller buffer; do not copy a previous run's buffer blindly. This parameter does
not change torque, tracking, workspace, lease, or final grasp checks. When the
best step is only progress toward the goal, inspect its result and continue;
do not describe it as a completed top grasp.

`refine_pose(scene_review)` (CLI `refine-pose`) rechecks one underreached
Cartesian endpoint through fresh native and articulated geometry. It requires
the unchanged open pose and preserves dispatch intent to prevent duplicate
motion after interruption. Old self masks are not reused. Review the resulting
snapshot; refinement never establishes that a displaced target is centered.
If measured motion is zero, do not repeatedly submit that same correction.

`self_review` forwards the existing pose-bound, visually classified robot-part
review; inspect its bounded SAM overlay before executing. `native_contact_box`
forwards the existing fixed-orientation target-contact review: every fresh
below-margin native sample must project inside the reviewed region and the
full articulated sweep must pass. Neither option is a blanket obstacle waiver.

The default review set is every currently publishing configured camera; unavailable
cameras are recorded. An explicit task view set can be supplied with
`review_cameras`, or repeated CLI `--review-camera` arguments before the subcommand.
All specified views must be captured and reviewed; a missing frame is not dropped.
Capture and composition use the shared `hub.multiview.snapshot_all` API (MCP
`snapshot_all`), returning one comparison sheet by default. Inspect every panel
in that sheet first; open originals or original-pixel detail crops only where
contact or alignment is unclear. The receipt already contains `snapshot`; do
not capture again or compose a duplicate sheet. Operator policy258 establishes
this as the shared default; reduced panels do not justify skipping a camera.

The API measures the currently reviewed opaque top-surface pixel through the
accepted camera transform, derives the pad and flange goal from registered
vertical and tool geometry, checks both native and articulated sweeps, and uses
the existing public Cartesian approach. It checks measured downward direction
independently from each finger's placement. The default task pointing tolerance is 2°;
the current trial's positional acceptance is 8 mm and does not replace image
review. Set `pointing_tolerance_deg` (CLI `--pointing-tolerance-deg`) and a
`pointing_review` reason to change task acceptance; the same recorded tolerance
applies after approach, before closure and before the supported-cap rotation.
Labowner explicitly approved 5° on 2026-10-22 (knowledge266). Evidence-based task
tolerance adjustments may proceed without another approval; record their reasons
and retain independent contact review and native actuator/path/lease guards.
The numerical position-axis planner still seeks its existing 2° target around
each requested axis. If pure down has no candidate and the reviewed task
tolerance exceeds 2°, the API tries a small set of azimuths first at up to2.5°,
then at the reviewed tolerance minus2°. The flange target is recomputed from that axis
and the same jaw goal. This leaves room for measured underreach; actual downward
direction must still pass the recorded task tolerance before closure or turning.
Pad seating depth is explicitly a hypothesis. Only axial jaw-offset
tools are currently supported; other geometry is refused.

## Imported measurement and approach API, 2026-10-23

`scripts/triangulate_and_grasp.py::triangulate_and_grasp` imports the callable
`experiments/cap_rotation/triangulate_reviewed_point.py` and `grasp_from_above`.
It accepts a session containing `hub_root`, `arm`, `camera`, and optional
`approach` policy, plus only the trial's selections, output, seating hypothesis,
target review and optional pointing/hover overrides. It forwards the fresh
measurement internally and returns stage verdicts, ray residuals, measured
pointing, Cartesian residual and all image links in `result.json`. A rejected
measurement commands no motion; uncertain dispatch is retained and never retried.

```sh
python skills/grasp-from-above/scripts/triangulate_and_grasp.py \
  --session SESSION.json --selections REVIEWED_POINTS.json --output NEW_TRIAL \
  --pad-below-top-m .015 --target-review 'Actual matching cap disks in both views'
```

Select matching landmarks in current raw images; metric cameras must have accepted
calibrations. The remaining cameras still participate in final RGB contact review.
`--hover-m` stages orientation above the target and returns `needs_target_refresh`;
closure is prohibited there. Re-localize after orientation before descending,
because the target may have moved. Approach now imports existing measurement,
planning and motion functions; numerical deadband acceptance delegates to the
shared jaw-error audit and retains every original residual.

Live `experiments/bottle_inward/resume-top09` completed this composition in16.91s:
ray residual5.46mm (explicit6mm alignment hypothesis), downward10.19°, flange
residual3.45mm. Actual3-view review established a closure candidate. After normal
hold settling, `resume-contact10` refreshed the same pose and closed to0.6471,
versus empty0.0014. `continuous-loop13` then measured42.436° in a2.965s uninterrupted
stream; actual label orientation changed in all3 views. These establish this
approach/grasp/first turn on this bench, not a clean repeated loop or exact bottle
angle metrology. The broader pointing tolerance was only for the locked-cap body
trial. No calibration transform or native guard changed.

The final observation is bound to the same settled all-camera capture that the
reviewer sees, avoiding a second, older endpoint-pose reference. Actual pose drift
after that capture still needs a new current-pose review.

For the current five-driven-joint adapter, opt-in `solver='position_axis'`
solves the requested position and tool direction without adding an unnecessary
axial-orientation constraint. It fixes the non-driven wrist reading and uses
runtime model bounds. Both preview and public `Arm.move_to` use that solver;
the usual branch, path, actuator and lease guards remain active. The default
legacy solver is unchanged. Numerical reachability is not measured travel or
proof of a grasp. A live approach in run05 reached a 5.28 degree downward error
and displaced the target; it required fresh localization and correction.

Pad depth above the original 20 mm heuristic is an explicit trial, up to 40 mm,
requiring `pad_depth_review` to explain cap-wall overlap and neck/shoulder
clearance using current images and runtime tool geometry. This does not relax
the final pointing or opposing-contact checks. A depth measurement at a narrow
cap rim can instead measure the background: inspect the source image and use
consistent multiview correspondence when necessary.

Both `pointing.passed` and the fresh, pose-bound, hash-bound contact decision are
required before closure. A hidden finger, rim contact, displaced target or stale
image prevents closure. The result is `closed_unverified`, never successful grasp
based only on aperture. Verify attachment in fresh actual imagery before lifting,
carrying or turning an attached object. Those operations are separate APIs.

`approach_unreachable` is a numerical planning result, not measured physical travel.
`approach_interrupted` retains exact geometry/load evidence. Inspect the rejected
path video and current state before correction. Do not automatically replay a
possibly dispatched move or closure. Existing native safety thresholds are not
changed; contact labels may name only currently reviewed authorized objects.

## Fast start in a new place

1. Check runtime arm/tool/camera facts, calibration and own lease.
2. Inspect a current image and select the opaque target top center, normalized in
   raw image coordinates. Review the whole direct approach and object surroundings.
3. Call `run()` with a new artifact directory and explicit pad-depth hypothesis.
4. Independently inspect both fingers when requested; resume through `close()`.
5. Verify the object actually follows before calling a higher-level carry/turn API.

This version composes existing checked adapters in `experiments/bottle_to_front`,
`experiments/molmo_er_grasp`, and `experiments/position_calibration`; it is not a
standalone install. Those paths and their existing dependencies must accompany
promotion. It does not require today's joint poses or pixel coordinates.

## Evidence and bench dependencies

Created 2026-10-21. Fifteen offline tests check independent pointing/contact gates,
stale images, changed poses and prevention of repeated closure. Live integration
results are recorded in `experiments/cap_rotation/run02/`; no complete grasp or
cross-bench replay is claimed before its actual-image verification.

The first live composition reached downward axis error 0.952° and Cartesian goal
residual 2.41 mm (`run02/top_api02`). Actual head/side/RealSense images contradicted
a centered cap grasp; the target had moved. The API refused closure with
`target_displaced`. No cap rotation or successful grasp was established.

The head camera's cap depth differed by about 0.12 m from head/RealSense ray
triangulation; the latter had 0.54 mm ray residual and agreed with RealSense depth
within approximately 10 mm. These are correspondence/consistency measurements,
not absolute accuracy certification. A side landmark was occluded and failed the
5 mm ray-residual test, so it was not used as a target. The API also accepts a
fresh `target_measurement` report from the saved triangulation diagnostic instead
of a pixel. It keeps that provenance and does not change camera transforms.

`make_snapshot.py` creates a comparison sheet, optionally adding unscaled crops
from explicitly reviewed raw-image regions. Originals are retained. One three-view
sheet with crops took 0.191 s to compose; this is rendering time, not measured
visual-review latency. Use the overview to compare views and the original/cropped
images to judge finger contact; do not claim a grasp from reduced thumbnails.

The current opaque cap pixel is selected by the caller; semantic localization
and finger judgement are not automated. The approach uses the stock tool's
axial jaw geometry and current five-joint Cartesian adapter. A direct approach
is checked as a complete sweep; an unreachable hover is not silently tilted or
replayed as if it had succeeded. Cross-site bring-up time is not yet measured.

## Operator requirement for lid opening and closing

Run08 on2026-10-22 reached1.95° and then3.70° measured downward error under
the reviewed5° acceptance. Neither was a successful grasp: the first approach
displaced the bottle and the second tipped it before closure. No cap turn ran.
Native load guards reported no fault. A cap-wide contact exemption during an
orientation-changing sweep does not establish object stability; do not replay
that approach as a proven grasp. Review target movement separately and resolve
the approach/contact geometry before further physical trials. Evidence is in
`experiments/cap_rotation/run08/OUTCOME.md` and its actual multiview images.

Labowner, 2026-10-21: 「蓋を開け閉めする際は必ず対象物の真上から」.
Opening and closing a lid requires a directly-above target position, measured
downward pointing and separately reviewed opposing finger placement in all task
views. Apply the same requirement immediately before either direction of rotation.
If this pose is unreachable, resolve positioning or report the concrete blocker;
do not substitute an oblique cap turn. The configured pointing tolerance is a task
acceptance threshold, not permission to choose a tilted approach.

For a supported regrasp, `review-current-pose` starts a new all-camera contact
review without moving. The CLI `close --bind-reviewed-interpretation
--capture-after` binds actual supplied judgments to those images, closes through
the existing contact gate and returns a fresh three-camera snapshot in the same
call. Binding hashes does not generate or approve visual judgments.

Run11 measured an empty47.887degree reset with bottle unchanged, followed by a
fresh all-camera regrasp. Use `experiments/cap_rotation/rewind_empty_wrist.py`
only after independently verified supported release and review of the entire
empty sweep; keep the bottle in collision geometry. Its signed reset angle is
chosen from runtime available travel and is excluded from the object's journey.
For loaded turns, `turn_supported_cap.py --bind-reviewed-interpretation` combines
the public angular goal and post-turn snapshot. Every resulting image still
needs inspection; commanded angle or API completion alone cannot certify body
rotation. Full360out/360back remains unproven.
