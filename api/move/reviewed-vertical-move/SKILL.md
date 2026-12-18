---
name: reviewed-vertical-move
description: Combine current-image fixture-centre selection, model-plane measurement, whole-tool height description, native approach/retreat and camera evidence; also supports runtime vertical/pointing moves.
---

Read runtime robot facts, calibration readiness and the workspace motion protocol.
Inspect the actual scene and full object envelope first. A held object requires
verified attachment; an empty move requires verified release/support. This API
does not infer those judgments or relax native guards. A reviewed successful
Cartesian reference can be reused through the optional fast path below; joint
trajectories are always planned from current feedback.

## Fast start in a new place

For the portable fixture-centre workflow, start with
[portability.md](references/portability.md). Public Python entries are
`reviewed_vertical_move.approach_fixture(...)` and `retreat_fixture(...)`.
The fixture helper composes this module's existing measurement/motion APIs;
it does not introduce another planner. It selects a camera and surface from
fresh images, reviews the projected marker, corrects selection in the same
exposure, and reads vertical, jaw offset and held joints from runtime hardware.
`mode='observe'` measures without planning; `mode='plan'` needs no arm lease;
`mode='execute'` uses the caller's own lease. Missing native driver APIs remain
explicit in the result. Different robots need their own hardware adapter and
local model/calibration; simulated adapter tests are not physical qualification.

After an actual image-reviewed empty-hand success, call
`register_fixture_success(...)` and pass the resulting `reference=` to
`approach_fixture`. The existing reach-reviewed-fixture-pose API compares fresh
support and overhead patches; a matching scene skips LLM centre selection and
uses one public Cartesian route through the measured entrance and endpoint.
Large scene/hardware changes use `reconstruction_options` to rebuild from fresh
captures, or a caller-supplied current-geometry fallback. See
[the registration contract](../reach-reviewed-fixture-pose/references/fast-reference.md).

For the lower-level vertical/pointing workflow:

1. Create session JSON with `config.hub_root`, `arm`, `camera`, `motion_phase`
   (`payload` or `empty_free`), reviewed `planning_margin_m`, and explicit
   `contact_label` names whose actual masks were inspected. Set `execute: true`
   only for the authorized physical workflow; default is false.
2. Call with the changing distance, optional pointing change and actual review:

```bash
python cap/cap_rotation/reviewed_vertical_move.py \
  --session vertical-session.json --distance-m 0.04 --toward-down-deg -5 \
  --scene-review 'Actual empty tool and clear upward sweep reviewed in all views'
```

Python entry: `reviewed_vertical_move(session, distance_m=..., scene_review=...)`.
For a named-point depth audit followed by this move, use the same entry with
`measurement_camera`, `measurement_points`, and optional
`measurement_target_frame`, `measurement_table_point`, `measurement_window_px`
and `measurement_output` (CLI uses hyphens). It imports `measure_scene` before
the existing fresh-state planner and movement. The result's
`stages.measurement.result` contains every sample and the annotated image link;
all motion verdicts and post-motion images stay in the same report. Selections
are supplied anew on each call and never inherited from a session. The selected
depth surface still needs visual interpretation; measurement is not support or
release verification. `--plan-only` performs measurement/planning without motion.

`--measurement-vertical-only` projects the measured target-to-reference difference
onto the runtime vertical. This permits measuring visible support away from an
occluded hand without inadvertently translating the hand to that sample's XY
position. The original full difference remains in the report. The support plane,
selected point and current tool must still be interpreted from actual images;
the result does not establish physical contact or correct a camera transform.

For object reconstruction followed by the same current-state motion, call
`reconstruct_and_move(output=..., reconstruction_options={...}, **move_options)`
or add `--reconstruction-options CURRENT_RECONSTRUCTION_ARGS.json` to this CLI.
The JSON supplies the existing `reconstruct_object` API's target, capture (or live
capture), hub/scene roots, specialization and completion style. Python callers
can pass `select_move(scene)` to derive the motion arguments from the returned
model and reviewed scene. This function composes the lower APIs; it is not an
automatic collision-free route planner. Inspect the model's measured surfaces,
inferred geometry and current images when choosing a route.

An explicit `--reconstruction-receipt PIPELINE.json` continues a reviewed scene
without rerunning reconstruction. Its original capture and readiness flags are
retained; only the lower mover's arm state, aperture and camera evidence are
fresh. `stages.scene` and `stages.move` retain both results, numbers and image
links in one report. `--plan-only` runs the same composition without dispatch.
Requested extra capture and API search remain composed. An exception after
dispatch reports unknown motion outcome and never automatically retries.
After an actual move, the adapter also renews its existing own lease through
`hub.leases.renew` and includes the receipt in `stages.lease_renewal`. It does not
renew read-only plans or acquire another lease on failure. A renewal failure
remains visible without overwriting the physical motion result.

For a dark support whose depth returns the background, a named selection can
intersect the current RGB ray with a reviewed reconstruction part instead of
fitting a new table plane:

```json
{
  "support_entry": {
    "pixel": [0.4, 0.5],
    "model_plane": {
      "completion": "CURRENT_MODEL/corrected/completion.json",
      "scene_report": "CURRENT_MODEL/report.json",
      "part": "reviewed_support"
    }
  }
}
```

The pixel is a new-image selection, not a reusable target. The selected part
must contain `plane_height_m`; its scene report supplies the measured level
frame. `measure_scene` calls `model_scene.part_plane_in_camera`, the current
accepted camera transform, and `hub.vision.ray_to_plane`. It retains raw depth,
model source and readiness. Supply this file through `--measurement-points`,
name `support_entry` as `--measurement-relative-target`, and select the current
tool reference and upward offset for the task. No table-point argument is
needed for this mode. Model coordinates remain valid only for the reviewed
fixture arrangement; a changed lab needs its own reconstruction and images.

For a centre target, replace `pixel` with `centre_pixels`: two normalized
points on opposite boundaries, or three or more points forming an ordered
outline. The same API projects every boundary into the model plane before
computing its metric midpoint or polygon area centroid. This avoids a biased
image-space average under perspective. A central aperture can locate the
centre but does not establish solid support. Choose new boundaries from the
current fixture; retain the source image if a subsequent arm pose occludes it.

Pass `--fixture-model FILE.json` with `completion`, `scene_report`, and a list
of overhead/support `parts` to attach `planned_tool_height` and
`measured_tool_height` to the motion receipt. This calls `model_scene` and
`hub.clearance.tool_parts/link6_pose`: current opening, mounting and native
planned poses determine the full housing, wrist link6 and finger envelope.
Results include height bounds and signed horizontal bound separations for
each part. They are advisory dimensions, not nearest-surface distances or
collision certification; upstream links, hidden structure and motion between
knots remain unverified. This adds no motion gate or replacement path check.
Review the actual upper gap and fixture position in the returned camera views.
Another lab supplies its own model, accepted camera transform and current
boundary selections; no target pixels, poses or angles are stored as defaults.

Real `placement03/centre04_entry` exercised both additions on 2026-10-29:
the empty gripper reached the central-opening target with a5.65mm native
position residual and0.215degree closing tilt. Current images showed it farther
inside the stage than the prior edge entry, with visible upper/lower gaps and
no native contact fault. Aperture was0.4043. The full-tool top versus saved lamp
underside height difference was73.8mm at the endpoint; this is model-derived,
not an independent physical-clearance measurement. A rejected *unexecuted*
down-pointing candidate gave only15.4mm on its route; retaining the shallower
measured pointing objective gave75.8mm or more at planned knots. Thus the
description informed route choice, without adding a controller refusal.
The target was35mm above the stage plane; this was hovering, not supported
seating. Empty-hand success does not establish clearance for a carried flask.

The 2026-10-29 empty-stage trial exposed a selected-table-plane failure: the
side depth fit picked a non-table surface and sent the empty hand away from
the microscope. Using the retained model plane corrected that measurement.
Runs `placement02/empty_stage24_return` and `empty_stage25_low` then placed the
empty hand above the stage and opened it, with visible gaps in side/RealSense
images and no native contact fault. The final requested jaw offset was25mm,
encoder-derived residual7.44mm and closing tilt0.157degrees; these are not
independent physical-clearance measurements. `empty_stage26_retreat` withdrew
without visible fixture displacement. This verifies empty entry/opening/retreat,
not supported seating, flask placement or a replay at another lab.

The 2026-10-29 `placement01/final_withdrawal` attempt exercised this addition:
the empty hand withdrew with a measured 2.77 mm flange residual, the returned
three-camera image showed separation from the flask, and the same API renewed
the existing lease. Robot-free regression coverage passed 174 tests. This
verifies the move/evidence/renewal composition, not a grasp or placement.

On 2026-10-29 the cached-scene composition executed empty supported-push trials
on the foreground table, with all-camera evidence. The flask moved/rotated but
did not reach the desired pickup area. This is integration evidence only:
no successful grasp, microscope placement or cross-lab replay was established.
At this bench the refused head camera supplies RGB only; side/RealSense supply
accepted metric observations but cannot see the foreground pickup contact.
Another lab must measure its own support and tool geometry and choose views
that show the intended contact; do not copy these trial poses or pixels.

The output directory is generated, or supplied with `--output`. Changing the
phase or labels overrides the stored common policy for this call. Current scene
review and distance are never inherited. No coordinates are stored in config.
Use `--plan-only` to override a session's execute setting without robot motion.
`--duration-s` forwards the existing public motion duration to both the preview
and execution. The fitted composition accepts the same Python/CLI argument, or
`duration_s` inside its sequence's `--fit-options` JSON. Omitting it preserves
native defaults. This is a trajectory timing input, not total wall time: native
pointing duration, segment setup and settling still apply. Duration forwarding
has robot-free coverage; shorter complete transfer timing is not yet verified.
The fitted composition also forwards `target_normal` / `--target-normal`
to the existing `level_destination` optimizer. Omit it to preserve the current
source direction. Supplying it requests a changed observed object direction;
the source is a current visual hypothesis, and the result still requires image
review. `max_plane_tilt_deg` continues to report the sampled change from the
source, not the final target error. The fit's `tilt_deg` reports target error.
It does not establish a horizontal broad face or supported placement.
`--yaw-deg` forwards the existing planner's tool-axis yaw about runtime vertical
(trial bound20degrees). It preserves requested jaw translation and downward
inclination; it is a pointing correction, not an independently measured axial
bottle turn. Inspect the whole resulting object sweep before execution.

3. Read one result: `stages.plan` includes validity/reasons/residuals;
   `stages.path` contains native and articulated checks with refusal evidence;
   `stages.motion` includes actual result, error and final state;
   `stages.capture_after` includes every original image and the combined snapshot.
   Stage and total elapsed seconds are measured separately. `snapshot_stage`
   explicitly distinguishes a before image when motion/capture did not complete.
4. Inspect every returned panel and originals where needed. Do not manually run
   the planner followed by the move adapter or recapture a current returned sheet.
   Invalid plans stop before dispatch; interrupted motion is not retried.

An exclusive session lock and durable `inflight` marker prevent repeat dispatch
after process interruption or an unresolved move. Inspect receipt and hardware
before resolving that marker. A native fault never becomes automatic approval.
If command completion is uncertain, `motion_outcome_unknown` stays true.

## Scope and evidence

Existing reviewed translation range is10--80mm; fixed-jaw pointing trials are
2--5degrees. These are task-adapter bounds, not physical travel measurements.
The planner derives vertical, geometry and current state at runtime. Native
torque, tracking, workspace, lease and command guards remain unchanged.

The earlier one-call adapter physically executed run11/empty_lift9 (40mm upward
jaw request and5degree away-pointing; measured flange residual2.13mm, no error).
The session/report extension is tested offline for invalid plans, partial native
stops, no automatic retry, evidence provenance and plan-only mode. Live results
for the extension are recorded separately; no cross-bench replay time is claimed.
Dependencies: existing `plan_vertical_translation.py`, `move_reviewed.py`, shared
`hub.multiview`, and their current geometry/control adapters. Visibility on this
bench is strongest in side; cropped secondary views must be stated honestly.

Live extension run11/lift10_api_preview returned an invalid10mm lift plan,
2.135degree solver axis residual, no motion, and current3camera image links in
4.147seconds. Both held10_yaw15 variants returned valid plans and passing native
and articulated checks in23.25--23.49seconds including concurrent broker reads;
these were read-only previews, not successful motions.

The selected held10_yawn15_api then executed through the same session API:
native clearance13.5mm, articulated34.07mm, final flange residual0.10mm,
requested-axis residual1.0degree, no adapter error, total19.540seconds.
Every post-motion panel was inspected and the supported cap attachment remained.
This pointing move did not recover q5: it remained1.20419rad,0.00419rad beyond
its model bound. Position success is not joint-bound recovery or bottle rotation.

## Measurement composition trial, 2026-10-24

`microscope_to_table_20261024/lift394` called `fit_move_capture`, which forwarded
the current head-camera selections to this API. `measure_scene` returned four
named depth samples and an overlay in 0.098 seconds, then the existing planner,
public move and multi-camera capture ran. The closed gripper retained the same
flask and the whole body visibly rose in head, side and RealSense images. Native
flange residual was 3.31 mm, so the numerical status remains `goal_unconfirmed`;
visual verification establishes a retained-payload lift, not exact positioning,
supported placement or the requested ten-second transfer. This adapter took
43.40 seconds; the enclosing fitted composition took 48.19 seconds.

The combined report is `lift394/move/report.json`; the enclosing report is
`lift394/composition.json`. Post-motion image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792833491605926383.png

Related offline tests: 95 passed across `test_reviewed_vertical_move.py` and
`test_fit_move_capture.py`. They cover measurement ordering and argument forwarding,
durable failed measurements, exclusion of stale session pixels, and preservation
of lower motion verdicts. Successful image review does not overwrite a native
numerical verdict. Transparent flask depth remains ambiguous: a subsequent manual
two-view rim correspondence had 35.5 mm ray residual and was not used as a reach
coordinate.

## Fitted native-path integration, 2026-10-24

The existing `cap/cap_rotation/fit_move_capture.py --native-path
--duration-s SECONDS` passes its fitted flange goal and pointing axis through
this API's current-relative waypoint mode. It imports the lower APIs; the
legacy segmented mode remains available. Optional named-point measurement runs
before capture, and `fit_move_capture.py refresh --receipt COMPOSITION --output
NEW` refreshes native-path evidence without repeating movement.

Live stage499 carried the flask through the native path and stage500 refreshed
the same receipt. Movement/capture took9.730s, total fitted composition16.615s;
flange residual18.509mm left the body outside the intended stage footprint.
This is integration evidence, not successful placement or a ten-second transfer.
Do not promote this mode on that endpoint alone.111 no-arm tests passed across
the fitter, waypoint composition and reviewed-vertical-move tests.

## Observed reference-to-target approach

Use `--measurement-camera CAMERA --measurement-points CURRENT_SELECTIONS
--measurement-relative-target TARGET --measurement-reference-points NEAR FAR
--measurement-target-offset-m OFFSET --duration-s SECONDS` instead of
`--waypoint-deltas`. The existing named-point API measures the selected surfaces
at call time. Its `relative_point_delta` computes target plus runtime upward
offset minus reference mean; the existing movement API receives that relative
displacement. All source measurements, the calculation, native verdicts and
final image links remain in one report. Omit `--execute` for planning only.

OFFSET is an explicit approach hypothesis, not a measured accuracy or support
criterion. Reference/target identity must come from actual images. Transparent
or background-contaminated depth must not be treated as an actual contact pad.
Common translation bias cancels; camera rotation, depth errors and occlusion do
not. No model jaw point replaces the observed references. Pixel selections and
offsets are not inherited from saved sessions.

Live approach525 used side-camera pad/cap measurements and a17mm upper offset.
The same call moved and captured in10.820s, with4.907mm native flange residual.
Actual images showed the small flask remained supported and the pads approached
its cap. This is an approach trial, not a grasp or ten-second transfer.

Follow-up approach526 updated the observed pad pixels and used a-5mm offset.
The flask displaced under one pad despite no native load fault. Thus this
measurement handoff is not a proven cap-grasp method and is not promoted on
these trials. Keep the original load result and the independent collision event;
depth correspondence still needs improvement.118 offline tests passed across
measurement arithmetic, waypoint/fitted compositions and release evidence.
