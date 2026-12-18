---
name: microscope-imaging-cycle
description: Commission a level-jaw culture-flask microscopy cycle with measured stage localization, deterministic pose replay, PC imaging completion, and fixed tabletop unloading. Current implementation contains commissioning diagnostics; full autonomous transfer is not yet proven.
---

# Microscope imaging cycle

Status 2026-10-28: commissioning in progress. No complete autonomous sample cycle
has been executed. Do not treat the diagnostics below as a transfer controller.

## Task contract

Pick a table sample, return holding it to the measured initial pose in one API
call, place it at the illuminated centre of the stage, call `hub.imaging.request`
and `hub.imaging.wait_done`, regrasp, then unload at the configured tabletop spot.
Repeat until no unprocessed samples remain. The completed pile is not new input.
Keep the finger-to-finger closing line horizontal throughout manipulation.

After initial localization, steps from stage placement through unloading replay
saved Cartesian poses without LLM calls. Automatically relocalize after target
movement greater than 0.03 m or substantial scene change. This is an explicit
exception to general workspace advice against pose replay. Record poses as
site/run data, never embed them in portable control code. The current user's
Firstbench unloading reference is the table point below flange x=0.264 m,
y=0.030 m from the October24 release; its full reference and table intersection
still need verification. It is not a portable default.

Localize the stage without touching the microscope. A light stage-disc touch is
authorized, but the objective about 0.05 m above the disc must remain clear.
Those dimensions are the user's description, not new physical measurements.

## Current commissioning tools

1. Follow `empirical-image-calibration`, read robot facts and inspect all current
   camera panels with `hub.multiview.snapshot_all`. Use only passing camera
   registrations for robot-frame metric measurements.
2. Reuse `experiments/bottle_to_front/measure_scene.py` for reviewed opaque
   stage/target landmarks. It retains raw images, measured depth, table planes,
   explicit hypotheses, and the exact source exposure. Transparent depth can be
   background. A stage-edge point is not automatically its centre.
3. Use `align-grasp-direction` and `reach-tool-angle` to establish a level empty
   starting posture in free space. If roll stalls, inspect the actual receipt and
   use `experiments/empty_jaw_relief/plan.py --rank-level --angles-deg ...` to
   compare fixed-jaw pointing alternatives. That extension calls existing
   `rank_closing_alignment.alignment`; it does not change motion limits.
4. `scripts/inspect_route.py --hub-root HUB --arm ARM --output RESULT` records
   measured start feedback and model-predicted closing-line tilt. Add `--route`
   with JSON keys `waypoints_m`, `duration_s`, `rate_hz` to evaluate all samples
   of the native interpolation. The route is a hypothesis, never motion authority.
   It calls existing planning, sampler, geometry and alignment APIs.
   `scripts/prepare_approach.py` composes a fresh multiview capture, that existing
   named-point measurement, `clearance.grasp_target`, and route inspection. It
   accepts explicit retreat/standoff hypotheses; default is read-only and
   `--execute` calls the existing `move_reviewed` adapter. Optional `--level-config`
   selects the shared path objective and targets the runtime jaw point.
5. Public `Arm.move_path(..., level_closing=settings)` optimizes the closing
   direction against the runtime vertical while allowing pointing to vary.
   Settings supply held joint indices and Cartesian sampling resolution. It
   reuses shared pointing IK and the native streamer. Inspect the predicted
   route and returned measured encoder trace; neither is independent optical
   proof of exact continuous levelness. Use `review-grasp-contact` for physical
   contact and lift evidence and verify actual support before release.

## Fast start in a new place

Read that lab's runtime arm, tool and camera configuration. Measure stage centre,
objective envelope, sample dimensions and support plane there. Establish a level
initial pose and evaluate the entire planned route. Keep arm-specific poses,
limits and geometry in site configuration. SO-101 needs its own supported public
arm adapter; current Piper-specific internals are not evidence of SO-101 support.
New-site bring-up time and successful replay time remain unmeasured.

## Evidence and open work

Current run data is under `experiments/microscope_imaging_cycle/`. Stage-edge
RealSense depth samples measured about0.182–0.187m above the table; centre identity
is unresolved. At startup, the tool was empty and the operator confirmed the
flask already on the stage was imaged and should be removed first.

The initial modeled jaw tilt was30.480deg. `level01` requested+30.557deg and
measured+20.692deg before no-response. `level02` continuous correction requested
the remaining9.865deg and measured only+0.005deg. This matches the documented
positive wrist plateau near-0.94rad; do not repeat that direction. These are
observations, not a new imposed wrist limit or mechanical-range certification.

Pending: verified first removal, measured complete
stage/drop recipes, deterministic PC wait and resume, automatic moved-scene
localization, remaining-sample inventory, all physical cycles, and promotion
after a real successful integrated run. Tests alone do not complete these items.

`level03_pointing` subsequently used the existing public fixed-jaw pointing
adapter with a7deg direction change. Its final measured-state model tilt was
0.782deg; all-camera images showed empty fingers clear of the microscope.
`approach_plan01` did not execute: the full-rotation native interpolation predicted
3.714deg maximum jaw tilt and wrist goals on the far side of the observed
positive-roll plateau. The subsequent shared `hub.pointing`/`hub.motion` extension
adds the level-closing objective while holding configured joints at measured
values. `experiments/level_jaw_api/retreat01` executed an empty 80mm withdrawal:
377 measured joint samples gave maximum model-derived tilt0.854deg and final
0.298deg. Fresh three-camera images showed unchanged stage flask and empty tool.
This verifies one empty retreat, not a loaded transfer or complete cycle.
The isolated shared-source delta is `experiments/level_jaw_api/hub.patch`;
`baseline/*.py.txt` are inert audit snapshots, never imported implementations.
No stop, gain, limit, camera transform, or collision policy was changed.

The initial body-height hypothesis in `stage_approach_preview01` selected a point
to the right of the cap; later actual-image inspection showed the body extends
left. Do not execute that candidate. Use the opaque cap or newly reviewed body
correspondence; transparent-background depth is not the flask surface.

`stage_cap_approach01` then reached the cap standoff with no observed object
motion; measured model tilt max1.769deg, final0.281deg. The final approach02
reported an approach-load warning, about31mm target discrepancy and model tilt
max2.926deg. Images suggest the microscope moved with its supported flask.
Both warning and suspected collision were marked; no closure was commanded.
`recovery03` lifted the empty tool35mm along runtime vertical then withdrew80mm
along robot-x. Images show the empty hand clear and the flask still on stage.
Its max tilt4.651deg includes the disturbed starting posture, final0.315deg.
These are explicit recovery hypotheses and observed results, not replay poses.

After recovery, the existing capture-and-triangulate API paired the same visible
cap face in side and RealSense. Ray residual4.445mm, condition25.13; its position
differed from RealSense cap-pixel depth by about62mm. The two views agreeing
approximately does not independently certify either absolute position. Head
was refused (physical table-normal error17.18deg). The user explicitly authorized
standard head recalibration, including zero/home and calibration poses. Run
`20261028-004941` completed16 poses despite a300s MCP timeout. Automatic patch
fitting failed(image RMS20.6mm); reviewed finger-base marks also failed(RMS25.3mm,
depth53.9mm, table tilt11.24deg). Trying the existing constrained_fit initializer
did not resolve it(RMS25.1mm), so that source change was completely reverted.
No candidate was installed. Head remains refused; no grasp/removal succeeded.
The existing public park adapter finished near zero but reported reached=false
(maximum joint residual0.0541rad; final two segments made no progress). The final
image shows the empty hand clear of the microscope and the flask still on stage.
The stall was marked, the arm is holding, and the own lease was released.

The current unresolved condition is camera/target/tool correspondence, not a
lease or path-check refusal. Preserve the actual images and both failed fits.
Do not replay the pre-contact microscope coordinates: the fixture shifted.
Shared path promotion request `20261028-labowner-582b5f` is pending review; the
request and method import completed despite their MCP clients timing out while
calibration occupied the server. Avoid duplicate submissions.

Read-only diagnosis later compared the native Oct24 passing run with Oct28:
the first flange translations were39.27mm and39.70mm and both image shifts
were34px. Marked depths were0.83057m and1.28906m; marked depth-space travel
was40.60mm and83.30mm. The marks are different fixed locations on the gripper,
so their absolute depths are not a same-surface calibration comparison; the
similar image motion but different depth-space motion motivates a sensor/stream
investigation. Do not derive a replacement transform or scale from these numbers.
Current capture depth median was1.33008m. Some live metadata reads reported
0.071–0.072m, inconsistent with the archived depth array; the cause is unknown.
An existing camera-only reconnect adapter restarted head through its supervisor:
frames resumed but median depth remained1.31836m in the next saved capture.
No arm motion occurred during this diagnosis. Head remains refused; side and
RealSense physical checks currently pass. Fresh images still show the supported
stage flask and empty hand clear of the microscope. A physical approximate
head-to-table distance was requested to distinguish sensor distance from image
geometry. No first removal or autonomous cycle has succeeded.

`experiments/position_calibration/review_calibration_marks.py --audit-depth`
extends the existing native mark-review adapter with archived depth diagnostics,
importing the existing RGB-D overlay. Optional `--observation-directory` compares
a saved multiview observation. `--find-api-query QUERY` calls `hub.apis.search`
after review and writes both receipts to `combined_report.json` (directive133).
It never executes search suggestions. Run inputs remain explicit; no sensor
correction, acceptance threshold or robot pose is embedded. The offline test
`test_calibration_review.py` checks that distinct robot/depth motion is retained,
NaNs are handled in statistics, both reports are saved and source files unchanged.
Evidence is in `experiments/level_jaw_api/head_depth_*`,
`head_reconnect01.json`, and `head_after_reconnect_audit/`.

The next continuation tested the passing side/RealSense RGB-ray alternative.
`cap_triangulation05` measured candidate[0.51994,-0.12336,0.95450]m with
4.563mm ray residual per camera; this is a hypothesis, not an independently
verified grasp location. `prepare_approach --selections FILE` now imports the
existing capture_and_triangulate stage, then uses its same level-path stages.
It also retains the native measured_level_trace and displays execution status
and contact_load in its CLI summary. No additional motion refusal was introduced.

`triangulated_approach06` reached the proposed80mm standoff. Model-derived
measured jaw tilt changed from12.623deg at the near-zero starting pose to0.681deg;
this empty alignment segment did not keep the initially tilted jaws horizontal
throughout. `triangulated_pregrasp07` targeted25mm standoff, ended with10.03mm
jaw-point residual and measured tilt max2.235deg/final0.338deg. Its outer status
was needs_image_review, but contact_load.fault reported an approach warning:
joint4 first triggering rise0.518Nm, peak0.786Nm. Contact identity was not
established. The post-move lights were off when the request expired; light_on
restored them. Images still showed the cap beyond the gap, with finger geometry
partly occluded. No closure or final advance was dispatched. The warning was
marked when found in the detailed receipt; do not infer no contact from the
outer status or missing top-level error. The CLI regression test preserves this
warning even when planning valid=True and native completion says review needed.

`recovery08` withdrew80mm opposite the current measured tool axis and added15mm
along runtime vertical (explicit recovery hypotheses, not a replay pose).
Native jaw-point residual1.394mm, measured tilt max0.613deg/final0.455deg.
Fresh three-camera images show empty fingers clear of the microscope and the
flask remaining on stage. No removal or full cycle was completed. Current hand
is held in this clear recovery pose; repeating the previously stalled park was
not used as a prerequisite for resolving the camera/tool correspondence.
After failed native head calibration, a failed camera reconnect diagnosis,
and this two-view alternative with unresolved near-fixture load, further
manipulation needs external evidence to resolve target/tool correspondence.
The pending physical head-to-table distance question remains unanswered.
