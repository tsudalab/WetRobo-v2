---
name: grasp-from-above
description: Compose fresh target localization, checked downward approach, independent measured pointing and per-finger image review, and guarded closure into one resumable top-grasp API.
---

# Grasp from above

## Select the grasp part, operator correction 2026-10-25

For carrying a flask whose body fits between the open fingers, prefer a body
grasp. Determine fit from the current object/opening or an explicit operator
observation, not an assumed universal flask size. `TopGrasp(body_fits_opening=True)`
or CLI `--body-fits-opening` selects the body in the default `grasp_part='auto'`
mode. `--grasp-part body` names it explicitly; `--grasp-part cap` remains for a
task that specifically needs the cap. Unknown fit is not a measured width.
The selected part persists in `receipt.json` when the same attempt resumes.

Body review uses the body's identified reference face and opposing body walls,
with `consistent_with_body_grasp` for every camera. It reuses the same alignment,
per-finger review, closure and capture APIs. Cap evidence does not establish body
contact. Legacy cap review and its keys remain available for cap tasks.

Preserve an orientation the operator has accepted as sufficient. Do not change
it merely to improve an inferred plane angle. The operator's supplied photograph
matches `face586`; further pointing in `face587` was unnecessary. A reference
pose can guide orientation restoration, but moved objects still need current
localization and per-finger contact review. No recorded pose is a general default.
Offline tests do not establish a successful physical body grasp or promotion.

## Search and grasp in one call

For a repeat from an already reviewed open body-grasp pose, use the same entry:

```sh
python skills/grasp-from-above/scripts/grasp_from_above.py \
  --hub-root HUB --arm ARM --camera CAMERA --run NEW_RUN \
  --body-fits-opening transfer-reviewed --options CURRENT_OPTIONS.json
```

`TopGrasp.transfer_reviewed` imports `reviewed_vertical_move`, which imports
`move_path_and_capture`. The options are the lower API's current named measurement,
route and duration arguments, `scene_review`, and explicit `grip_before` /
`grip_after` mappings for public `Arm.grip`. Common arm/camera/output come from
the session. Grip actions are never inherited from a previous route/session.
Omit `grip_after` when release still needs separate support review. Dry-run
(`execute:false`) plans without moving or gripping. Interrupted paths do not
open; uncertain grip dispatch is recorded and is not replayed.
When the public close verdict is `closed on nothing`, the same call restores
the measured initial opening and captures the current scene for relocalization,
returning `needs_regrasp`. It does not traverse the payload route empty. This
uses the hub's existing verdict, without another width threshold. Do not repeat
the same close from an image that the failed attempt may have displaced.
The default transfer event reviewer passes a public empty-close recovery to the
existing `move_capture_and_mark_event` backend, labelling its measured verdict
and timestamp without claiming visual grasp evidence. Other results remain for
actual image review; a caller can supply its own `event_reviewer` callback.

This repeat entry assumes current opposing-pad and approximately aligned body
face evidence. Use the normal approach/face-review flow for a new or displaced
target. Preserve a sufficiently aligned pose; the repeat entry does not silently
perform another roll or claim automated face recognition. The complete carried
object route and source/destination supports remain current trial judgments.
Public attached-payload monitoring does not detect all slip. Final images, not
the width or endpoint, determine attachment and supported placement.

The native path now optionally includes explicit grip actions on either side.
Each is a call to `Arm.grip`, with its complete feedback and elapsed time saved.
The lower `elapsed_s` includes planning, both grips, travel, hold and final
capture. `manipulation_through_capture_s` starts just before the first grip.
The upper elapsed time additionally includes fresh measurement and pre-capture;
neither excludes time by substituting nominal trajectory duration.

Trials703/704 completed table→stage and stage→table through the folded grip/path/
open composition. The actual final images showed the flask on each support and
the fingers open. Lower complete-call times were9.178/8.821s; first grip through
capture8.568/8.149s; upper measurement/motion calls10.464/11.622s. Preparation and
between-call visual review were additional. Thus these are supervised fast
manipulation legs, not complete ten-second autonomous cycles. Runtime source-body
heights were explicit hypotheses, and full measured orientation was preserved.
Trial705 through the new `transfer-reviewed` CLI then missed the body: aperture
0.0057, and the flask stayed on the table while the empty gripper travelled.
It is a failure, not an8-second transfer. This motivated the public-verdict
reopen/recapture recovery above. Do not treat a successful placement as proof
that the next regrasp remains centered; inspect and remeasure the actual body.
Trial708 then exercised the recovery through this CLI on the real arm: the
public empty-close verdict restored the measured opening and captured all views,
with no payload route dispatched. Lower complete-call time was2.285s. This
verifies empty-grasp recovery, not a successful transfer or a ten-second cycle.

To refresh evidence after a transfer without replaying the move, use the same
run with `refresh-transfer [--output NEW_CAPTURE_DIRECTORY]`. This imports
`capture_for_reviewed_move`; `current_observation` contains the fresh capture
status, measured state and image links. The historical motion verdict, numbers,
snapshot and capture history remain separate. No grip or motion is issued.
The read-only refresh was exercised on710 after the bench light returned.
Later713/715 both exercised empty-close recovery without dispatching a lift
(openings0.0043/0.0171). Projected body/gap overlap was insufficient: image-edge
depth sampled background, and pad insertion remained unresolved. These failures
do not qualify the new entry for promotion as a successful grasp-transfer API.

For grasp followed by a reviewed lift/retreat, use `--continue-args NEXT.json`
on the same command. The file may contain
`{"reviewed_vertical_move": {"hub_root": "...", "arm": "...", "camera": "...",
"output": "...", "native_path": true, "distance_m": 0.04,
"preserve_rotation": true, "duration_s": 1.5, "motion_phase": "payload",
"scene_review": "Current post-close image judgment", "execute": true}}`.
Distance and duration above are example hypotheses, not defaults or replay poses.
Supply the reviewed options after inspecting the current close image. JSON null
finishes without movement. No catalog query is required for already selected APIs.
An optional `--find-api-after-query` retains the search stage when it is useful.
Python callers use `TopGrasp.act_and_continue(action, continue_with=reviewer)`;
the callback receives the actual first receipt and optional search record.
For action → search → action → search, give the first command both
`--find-api-after-query FIRST_QUERY` and `--continue-args NEXT.json`. The next
CLI argument list includes its own `--find-api-after-query SECOND_QUERY` and
a fresh run directory. Execute only the first command; do not insert separate
MCP searches. The parent `api_sequence` contains the second action's complete
nested sequence, including both actions' verdicts, measured values and images.
For Python, the continuation calls the next session's `act_and_continue` with
its query. It receives actual first-stage evidence before choosing the next
action; neither a catalog suggestion nor an old run supplies a motion target.
Interruptions are saved and re-raised without replaying either action. This
four-stage composition has arm-free coverage; physical qualification must be
recorded separately before promotion.
For search → action → search → action, use `--find-api-query FIRST_QUERY`
with `--continue-args NEXT.json`. Give the next argument list its own
`--find-api-query SECOND_QUERY`, fresh `--run`, and current action arguments.
Run only the first command. Both searches are now ordered `find_api_before`
stages in the combined `api_sequence`, including when the following action
is interrupted. Python callers pass `query_before=...` to each session's
`act_and_continue`; the existing `query=...` remains the post-action search.
Each action still measures its current state through its existing lower API.
Search results are advisory and do not choose or authorize the next movement.
This extends the existing composer after the directive131 catalog search;
no parallel runner or copied motion implementation is needed.
The existing vertical-move function is imported, with its full result retained
alongside the grasp in `api_sequence`. No uncertain dispatch is retried.

Trial683 used `approach-step --preserve-rotation --duration-s 2` to retain its
reviewed full orientation and hand the actual post-motion frames to contact
review. Trial684 used the combined continuation to lift the whole flask, verified
in all three cameras. Trial687 carried it to the stage; release690 and empty
withdrawal691 left the flask independently on the stage. These are supervised
task results, not a ten-second transfer or a replay certification.

Use the existing command with `--find-api-query QUERY --find-api-limit N`;
do not precede each attempt with a separate MCP `find_api` call. Read the
returned `api_search` together with the grasp verdict, measurements and images.
Trial675 used this combined entrypoint and retained an interrupted face correction
without descent or closure. That interruption is not a successful grasp.

For an observed direction-specific roll stall, `--face-auto-roll
--face-roll-direction -1` (or `1`) forwards the reviewed direction to the existing
`HubAlignmentAdapter`. Omit it to consider both directions as before. The lower
API computes the angle from current landmarks and geometry; this is a trial
choice, not a fixed angle, newly imposed motion limit, or automatic retry.
After a partial rotation, inspect the fresh returned image before continuing.

### Action and raw-image detail in one result (2026-10-25)

Every saved action result now includes `review_detail`: the selected camera's
current action image, original-pixel crop, source SHA256, capture timestamp,
pixel box, scale, rendering time and published image link. Existing
`--face-camera`, `--face-detail-box` and `--face-detail-scale` arguments also
select this post-action detail. Without a box it enlarges the full raw frame.
Post-close images take precedence over pre-close evidence, including the top-level
and CLI `snapshot` overview. A missing post-close overview is omitted rather than
returning the pre-close overview as current. Changed source pixels
produce a new detail; repeated saves reuse the same result. Missing imagery or
publication errors are recorded without replacing the motion/contact verdict.

This extends `TopGrasp` after a catalog search found no composition of
`grasp_from_above` and `audit_calibration_depth`. It imports the existing
`face_alignment.render_alignment_detail`, which calls `pixel_zoom`; it does not
reimplement image processing or audit calibration from a crop. No additional
capture, robot motion or separate image command is needed. Offline tests verify
post-action provenance, camera selection, exact pixels, cache invalidation and
failure handling. Promotion requires a successful real task through this version.

Live evidence: `body615_approach` used this version for an actual downward
approach, then a body closure with post-close imagery. Original-pixel detail
rendering took 0.0112 s after approach and 0.0102 s after closure. The closure
stopped at aperture 0.41143 / reported jaw width 28.7 mm. Separate
`body616_lift` verified the same whole flask rising clear of the table in three
views (about 34 mm measured vertical flange rise). This establishes that body
grasp continuation, not a completed microscope transfer or ten-second leg.
The lift API took 10.871 s including evidence; its native 6.04 mm endpoint
residual remains recorded as `goal_unconfirmed` rather than silently relabelled.

`body630_stage_alignment` subsequently used `--find-api-query` inside the same
grasp command, corrected the current body-face direction once, approached and
closed with post-close capture/event review. Search took 0.6953 s; action-detail
rendering took 0.01487 s after approach and 0.01484 s after closure. Closure stopped
at ratio 0.4129 / reported 28.8 mm. `body631_stage_lift` independently showed the
whole flask leaving the microscope stage; measured vertical flange rise was
about 46.9 mm and endpoint residual 3.67 mm. Its 16.881 s API duration is not a
ten-second transfer. `body633_table_hover` confirmed continued whole-body carrying.
The top-level post-close overview correction was exercised by the existing
event-only resume on that actual receipt, with no repeated closure. The combined
grasp/detail tests passed 87 cases; 71 additional lower-adapter/geometry tests
passed. See `experiments/microscope_to_table_20261024/continuation617_630.md`.

`--face-pointing-tilts-deg` supplies absolute inclinations from runtime down,
not changes relative to the current axis. Select candidates appropriate to the
current task; neither the 55degree body-carry candidate nor its image landmarks
are defaults for another object or run.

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

## Face alignment (cap-specific details below), 2026-10-24

### Closure, current images and event review in one call

`TopGrasp.close_with_evidence` now imports the existing `close_reviewed` function,
`capture_views` / `capture_and_find_api`, and the existing exact-view event adapter
in `move_reviewed` (which calls the MCP `mark_event` backend). Pass `duration_s`,
`settle_s`, optional `find_api_query` / `find_api_limit`, and a `review_event(result)`
callback. The callback reviews the actual `postclose_views` and returns `views`
(the snapshot source), native `kind` or null, `note`, optional `task` and
`observed_at_s`. No event or grasp success is inferred from aperture alone.

CLI: add `--duration-s ... --settle-s ... --review-event` to `close`, with optional
`--postclose-find-api-query ... --postclose-find-api-limit ...`. The command emits
`postclose-event-request.json` and waits for the agent's exact-image judgment in
`postclose-event-review.json`. All closure numbers, search/capture receipts,
images and event outcomes remain in `receipt.json`. `close-event-review --review
FILE` resumes only the event stage; it never closes again. An inflight or unknown
event outcome is retained without duplicate submission.

The 2026-10-25 catalog search found this existing grasp flow and
reviewed-move-capture-and-event; this extends them rather than creating a second
grasp implementation. Offline tests cover interruption and event replay. The new
closure composition still needs a successful physical grasp before promotion.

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

## Compose an action, discovery, and reviewed continuation

Use the existing `--find-api-after-query QUERY --find-api-limit N` options for
every grasp action followed by catalog discovery. They now call the importable
`TopGrasp.act_and_find(action, query=..., limit=..., continue_with=...)` instead
of requiring another MCP turn. The lower action still reads current arm/camera
state. Both its verdict and the imported `hub.apis.search` result are retained;
search errors are advisory and do not replace the physical verdict.

For a three-stage workflow, provide a reviewer callback:

```python
result = session.act_and_find(
    lambda current: current.review_current_pose(scene_review=current_scene),
    query=current_question,
    limit=3,
    continue_with=review_and_run_next_action,
)
```

`review_and_run_next_action(first_result, search_record)` reviews the actual
returned images/state and invokes an existing TopGrasp action with current
arguments, or returns `None` when no next action is appropriate. A new approach
uses a new attempt directory; a close resumes its reviewed attempt. Search
suggestions never choose or execute a motion. `api_sequence` links one durable
report with all stage receipts, measurements, image links, timings and errors.
An interrupted dispatch is recorded and raised without automatic replay.

For an observed failure followed by a new action, use
`--event-before EVENT_JSON` on that same command, or
`TopGrasp.act_and_continue(action, event_before=event)`. The JSON contains
`kind`, `note`, `task`, and optional `agent` and `observed_at_s`. It imports the
existing `move_reviewed._event_api` / `hub.clips.request` backend and records the
event before invoking the selected existing grasp action. The sequence receipt
retains the event result and the action's verdict, numbers and image links.
An uncertain event write is retained without retrying; it adds no motion gate.
Do not record the same event separately with MCP. Event metadata is evidence,
not an authorization or a replacement for current-state measurement.

For action followed by event recording, add `--event-after REVIEW_JSON` before
the subcommand. After the action returns, this same process publishes its actual
receipt/image links and waits for the review file. Supply `kind`, `note`, `task`,
optional `agent`/`observed_at_s`, or `null` when there is no event. In Python use
`act_and_continue(action, event_after=lambda actual: reviewed_event_or_none)`.
This extends the existing runner and imports the existing event backend; it
does not infer contact identity or a successful grasp from a status string.
The order is action, event review/recording, optional search, optional reviewed
continuation. Each nested action can use its own event review. All measurements,
images, event outcomes and timing stay in `api_sequence`; uncertain event writes
are not retried and do not overwrite the physical verdict. Do not also call MCP
`mark_event` for the same event. Offline tests are not promotion evidence.

For a held object approaching support, the same entry also exposes
`seek-support --max-descent-m DISTANCE --duration-s SECONDS --scene-review TEXT
--table-point U V --execute`. It imports `experiments/contact_seek/run.py::main`
and returns the public descent classification and all camera images. A load
event alone does not establish support. After reviewing the actual object and
fixture, `release-support --execute` captures current views and reads
`RUN/release-support-selection.json`; it binds that review to those frames and
imports `experiments/microscope_stack/release_reviewed_support.py::main`.
The Python equivalent `release_support(review, execute=True)` accepts a mapping
or a callback receiving the fresh views. The result remains
`released_unverified` until the post-opening images establish independent support.
`--continue-args` can hand either result to the next existing action in one
durable sequence. Distances, support selections and review text are caller inputs,
not values copied from an earlier run.

Live trials735/736 on2026-10-25 exercised this imported descent/release pair:
the public descent measured52.30mm and classified `load_event_unclassified`;
separate fresh image review followed by opening left the small flask on the
microscope stage. Subsequent complete `transfer-reviewed` calls737/738 measured
10.299s down and10.045s up, including fresh capture, measurement, grasp, path,
release and post-capture. Trial739 reached9.521s down, but740 closed empty and
reopened without a payload path. Therefore these are working supervised
compositions, not a proven repeated ten-second cycle. Image selection/review
between calls is outside those timings. The evidence record is
`experiments/microscope_to_table_20261024/continuation725_756.md`.
Later751–754 completed two consecutive round trips with outer action times
9.989938/9.750934s and9.709547/9.695720s (down/up).755 missed its next grasp;
the public empty-grasp recovery reopened and recorded the failure without a
payload path.756 withdrew the empty hand and freshly verified the flask remained
independently on the stage. These qualify the imported event/recovery/support
operations on the real task, but do not establish reliable unattended repetition.

Trial724 used this entry to record a failed body grasp and refresh the current
images without replaying closure/lift. Closure initially reported8.3mm at0.35s,
but the post-lift aperture was0.0014 and the flask remained on the table with
changed orientation. This verifies the event/observation handoff only, not a
successful grasp, ten-second transfer, or promotion qualification.

`--face-auto-roll` reuses `align-grasp-direction`'s image-directed axial-roll
adapter within face review. It uses the selected face camera and current
geometry, then captures/reviews the actual resulting face. It neither assumes
that the requested angle was reached nor claims a grasp. Preserve a visually
accepted approximate alignment instead of repeatedly optimizing the angle.

The orchestration and axial adapter have robot-free tests in
`scripts/test_grasp_search_continue.py` and `scripts/test_face_correction.py`.
Software tests and a completed observation/search are not a successful physical
grasp or transfer and do not qualify these additions for promotion.

The CLI also accepts `--find-api-after-query QUERY --continue-args NEXT_JSON`.
After returning the first action's images and catalog result, it waits for the
reviewer to write a JSON list of arguments for the next existing grasp CLI action,
or `null` to finish. `TopGrasp.act_and_find` records all three stages together.
It calls the same parser/action functions directly; catalog text is never executed
and the JSON is not a shell command. The continuation still measures current
state and requires actual image judgments. Long review delays can age out the
original contact images; capture and review again instead of changing timestamps.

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
