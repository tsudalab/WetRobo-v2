---
name: microscope-imaging-cycle
description: Commission a culture-flask microscopy cycle with measured stage localization, deterministic pose replay, PC imaging completion, and fixed tabletop unloading. Current implementation contains commissioning diagnostics; full autonomous transfer is not yet proven.
---

# Microscope imaging cycle

Status 2026-10-28: commissioning in progress. No complete autonomous sample cycle
has been executed. The coordinator below has offline coverage but no commissioned
site binding; do not treat the diagnostics or synthetic tests as physical success.

## Deterministic cycle coordinator

`scripts/cycle.py::run_cycle(state_path, backend, hub.imaging)` now owns the full
order: inventory, pick, return to the measured initial pose, place on the stage,
request and wait for the actual PC signal, regrasp, unload, then select the next
unprocessed sample. It imports the existing flask-cycles atomic journal and
distance helper and calls the actual imaging APIs. It does not copy their code.
The older flask-cycles coordinator assumes a round trip on one support plane;
supported-cap-loop rotates a supported cap. Those assumptions do not implement
this microscope task, as recorded in the new module's reuse-audit docstring.

Normal transitions and wait polling need no LLM. The request ID is saved before
waiting; a timeout resumes that ID instead of requesting another exposure.
Wrong-sample or replaced requests never permit retrieval. Displacements greater
than the user's0.03m criterion, missing tracked landmarks, or a substantial-scene
change invoke the backend's deterministic localization. Only the deliberately
moved sample is rebased after a verified move; microscope displacement is not
silently accepted as expected motion. A claimed action with an uncertain result
requires its durable completion receipt, never a blind redispatch.

The backend interface is documented in the module. `return_initial` must call
one existing public Cartesian route API using the runtime measured initial
pose. Site configuration must supply the arm/camera IDs, measured stage routes,
objective envelope, sample-specific grasp recipes, fixed tabletop unload
reference, native motion options, and perception/verification implementations.
No Firstbench pose, pixel, joint angle or SO-101 limit is embedded in the coordinator.
`verify_stage` must establish present support and illuminated centering, including
after relocalization; `verified=True` from a mock is never that evidence.

**Not implemented/qualified:** a current physical site backend, automatic sample
inventory and scene tracking, automatic grasp/support/centering verification,
measured complete stage/unload recipes, SO-101 execution, and a physical cycle.
The runner is a callable integration API, not a runnable unattended robot CLI.
Ten coordinator tests cover full two-sample order, timeout/resume with the actual
imaging module on isolated files, wrong completion, uncertain dispatch, recovered
receipts, failed placement/centering, and moved targets/fixtures. Together with
the existing seven imaging tests and four release/search tests,21 tests passed.
These are offline results; no real imaging request or motion was sent by them.

The shared `tool_release_arm` now accepts optional `find_api_query` and
`find_api_limit` (directive140). It calls its existing release implementation,
then existing `tool_find_api`, and returns both receipts. Search failure retains
the release result. Use this combined call for the next applicable release;
the current arm was already released, so no lease was acquired merely to test it.
Live MCP processes may need their normal reload before exposing new arguments.
No promotion has been requested without a real successful use.

## Latest physical observation correction

Fresh parked-arm snapshot1793153760340491254 shows the new foreground flask's
pink cap in **head RGB**, previously hidden by the arm. The earlier statement
that it was outside every camera is incorrect. It remains outside the side and
RealSense metric views, and head registration/depth remain refused. Head RGB is
qualitative evidence, not an accepted robot-frame target. The operator cannot
currently reposition the flask. Do not move toward a guessed cap coordinate.

Current continuation `side67`/`side68`: user clarified equal finger heights.
The composed negative-roll search selected zero (no improvement within current
native command range), so no roll was dispatched. Its existing fixed-jaw
pointing alternative executed a current-state candidate. Native endpoint
residual was1.68mm and pointing error0.4deg; native `reached=false` is retained.
Encoder/model closing tilt changed11.979deg to5.388deg, not optical proof of
equal heights. Actual all-camera images showed an empty hand. No grasp or
alignment success is claimed and this addition is not qualified for promotion.
The user then selected the foreground transparent flask as the new sample.
`new_flask69_hover_plan` is read-only. A20mm body-height hypothesis and current
RealSense support-plane rays place the visible opposing outline points about
123mm apart, wider than runtime70mm maximum opening. The body is truncated by
the camera boundary and cap/neck are outside the available views. The first
point-prompt SAM result selected the table and was discarded; the subsequent
boxed result selected the visible flask fragment. Do not treat that cropped
fragment's50mm extent as full body width or transparent depth as its surface.
The operator was asked to move the flask toward the centre so the neck is
visible and replied that they cannot move it now. No approach toward this new
sample or closure has been dispatched. `new_flask70_park` folded the empty hand
clear; native `reached=false`, worst joint residual0.0534rad, wrist preserved.
The final image confirms the hand is away from the foreground flask; this is
not exact-zero success and does not complete the requested placement.

Latest correction: after the earlier horizontal-jaw waiver, the user explicitly
clarified "左右の指の高さを揃える": equalize the two finger heights, separately
from the tool pointing pitch. The user then reported that the stage flask had
almost fallen and requested a NEW flask be grasped and placed on the microscope.
Treat the old removal target and pre-contact fixture coordinates as superseded;
identify the new flask and fresh stage support before transfer. The report of
near-fall is operator evidence, not an independently measured fall time.
Standard zero/home
reset completed on2026-10-28 after side39 wrist stall and side40 empty recovery.
The earlier top-down suggestion was superseded before any top-down execution.

Latest inclined continuation (`side51`–`side64`): horizontal closing was not
requested or enforced. Public Cartesian pointing and sideways approaches ran
with measured axial wrist held; no closure was dispatched, and aperture remained
0.5971. Changing pitch cleared the palm, but the cap repeatedly appeared against
one fingertip rather than between independently visible pads. After `side60`,
RealSense showed the cap shifted roughly10–15 raw pixels with the approaching
hand, despite no rising-load fault. Event clips were recorded. `side61` confirmed
the empty hand separated and the flask still on the stage; old targets were
discarded. Fresh `side62` RealSense cap depth was1.108m with0.56 valid fraction,
and its measured-axis approach ran, but `side63` still did not establish opposing
contact. `side64` withdrew100mm and rose60mm by requested Cartesian deltas;
fresh three-camera imagery again showed separation and the flask on the stage.
These trials do not certify grasping, payload transfer, or precise cap depth.
Final `side65_park` used the existing `park_empty.py` after visual empty-hand
withdrawal. The arm folded clear and the final RealSense image showed the flask
still on the stage, but native parking returned `reached=false`, worst recorded
pose-joint residual0.0544rad. Do not report exact-zero success. Its parking
receipt used pose-driven indices0–4; Cartesian wrist6 availability is separate.

Reuse `reviewed_vertical_move.py --detail-camera CAMERA --detail-box ...` to
return enlarged original pixels in the same receipt as each move. Existing
`--resume-detail` appends another view without motion or recapture. The renderer
calls TopGrasp's existing detail API; no new crop implementation is needed
(directive138). Use `--previous-event-output` and `--previous-event-review` for
event review followed by recovery/continuation; `side58`, `side61`, `side64`
used this combined API with actual suspected-contact labels. The existing
composition/level-path regression suite passed37 tests after this continuation.

Latest authorization: the user explicitly resumed the full task with
"退避のみじゃない。動いて". The earlier retreat-only restriction is superseded.
Trials `no_head17`–`no_head30` moved the arm without head depth; guarded closures
`no_head20` and `no_head27` both measured the empty ratio 0.00143. No removal or
lift succeeded. After suspected microscope displacement in `no_head29`,
`no_head30_recovery` withdrew the empty, partially open hand; images show the
flask still on the stage. Fixture coordinates from before that contact are stale.
Historical "current pose" and pending questions below refer to their own trials.

The 50 mm free rise in `no_head17` reached a 0.58 mm model residual, with maximum
model closing-line tilt 0.385 degrees. Near-stage level-closing downward trials
`no_head21` and `22` instead had 20.43/21.93 mm residuals despite no rising-load
fault. The tips barely descended; supporting contact versus tracking error was
not resolved. Do not infer free space or successful lowering from no load fault.
Full-rotation free lowering in `no_head24` reached 0.74 mm residual and 0.40 degree
rotation error, but near-stage `25` had 7.79 mm / 3.21 degrees. This is not a
qualified precise grasp controller. Two top-down alternatives (`31`, `32`) were
read-only IK failures, with 37.61/26.36 degree pointing errors; they were not moved.

The archived native-log audit (`experiments/contact_seek/analyze_run.py --reports
... --hub-root HUB --output RESULT`) now reads these composed path receipts in
one offline call. In `21`, `22`, `25`, `29`, final joint5 measured-minus-command
errors were -0.0464, -0.0477, -0.0461, -0.0483 rad. Its signed load moved toward
zero by maxima 0.715, 0.711, 0.716, 0.680 Nm. In the free descent `24`, joint5
error was +0.00892 rad and maximum unloading 0.0757 Nm. These are archived
observations consistent with supporting contact, not proof of contact location
or its cause. They do not justify aiming farther down to overcome the residual.
The audit retains original unsigned-load verdicts separately and never reports
support contact as verified. No arm was moved to obtain this comparison.

## Task contract

Pick a table sample, return holding it to the measured initial pose in one API
call, place it at the illuminated centre of the stage, call `hub.imaging.request`
and `hub.imaging.wait_done`, regrasp, then unload at the configured tabletop spot.
Repeat until no unprocessed samples remain. The completed pile is not new input.
The latest user request requires equal finger heights; tool pitch may vary. Retain objective
clearance and independent grasp/support verification.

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
3. Use `align-grasp-direction` and `reach-tool-angle` only when the observed grasp
   needs an orientation correction; equal finger heights are now requested. If roll stalls, inspect the actual receipt and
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
6. Use `experiments/cap_rotation/reviewed_vertical_move.py` to compose current
   capture, relative movement, and final capture. For an observed event followed
   by a new attempt, pass `--previous-event-output` (the earlier event receipt's
   directory) and `--previous-event-review` (JSON with exact `views`, native
   `kind`, evidence `note`, and optional `task`/`observed_at_s`). The existing
   adapter records through `move_capture_and_mark_event` and `hub.clips.request`
   before measuring the new state; it never replays the earlier motion. A null
   kind records a reviewed no-event outcome. Already recorded events must not be
   recorded again merely to exercise the composition. Directive136 requires
   this existing composition for the next applicable recovery, not a new wrapper.

## Fast start in a new place

Read that lab's runtime arm, tool and camera configuration. Measure stage centre,
objective envelope, sample dimensions and support plane there. Establish a level
initial pose and evaluate the entire planned route. Keep arm-specific poses,
limits and geometry in site configuration. SO-101 needs its own supported public
arm adapter; current Piper-specific internals are not evidence of SO-101 support.
New-site bring-up time and successful replay time remain unmeasured.

## Imaging handoff for the deterministic controller

After verified supported and centred placement, use the shared
`hub.imaging.request_and_wait(sample, by=owner, timeout_s=...)`. It composes
`request` and `wait_done` and returns both receipts, including `request.id`.
When the wait times out, keep the sample on the stage and resume with that same
`request_id`; this does not send another imaging request. Normal repeated wait
calls belong inside Python, without LLM decisions. A replaced request or a
different sample completion is not imaging completion for this sample.

The CLI is `python3 hub/imaging.py request-wait --sample SAMPLE --timeout SECONDS`;
add `--request-id ID` to resume. Do not use `--auto-after` as proof of real imaging.
This helper does not perform placement, centring, retrieval or scene tracking.
The previously imaged stage flask was initially a removal-only task; the latest
operator request supersedes that with placement of a new flask.

`experiments/microscope_imaging_cycle/test_imaging_handshake.py` tests the real
module against isolated temporary state/log files. It found and now covers a
bug where `done(sample='other')` completed the current request. The shared fix
keeps waiting for the matching sample; unnamed PC signals remain compatible.
Seven tests pass, including the older done-plus-mismatch state that an already
running service may still write. No service was restarted. No live imaging
request or physical cycle was run to test this
change, and no promotion is justified by these tests alone.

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

## Foreground body attempt with head RGB, 2026-10-28

The operator resumed manipulation with head RGB for coarse guidance and the
accepted side/RealSense cameras for body contact review. This supersedes the
earlier conclusion that an invisible cap alone prevents any approach. Head depth
and its refused transform were not used. Side/RealSense table checks passed at
1.18/0.58degrees. The arm acquired its own lease and completed zero/home handover.

`body71_home` used the existing `capture_views.capture_and_find_api` composition
(directive141); no duplicate snapshot/search API was needed. `body72_hover`
through `body87_exit` reused `reviewed_vertical_move` with current measurements,
native level-closing paths, capture and detail rendering. Body height20mm and
hover offsets were explicit hypotheses, not measured flask dimensions. Selecting
opaque pad interiors improved the image correspondence compared with tip-edge
depth, which can include background. It did not establish a grasp.

`body77_roll` physically reached -59.649degrees for a requested -60degree empty
roll, with -0.351degree remaining. The shared reach-tool-angle verifier initially
failed before constructing Arm because it searched for a legacy rollout executor.
It now imports the runtime `hub.rt.right_joint_motion`; its parent preserves child
stdout/stderr when a receipt is absent. One offline diagnostic-preservation test
passes. `experiments/microscope_imaging_cycle/reach_tool_hub_executor.patch`
retains the shared fix. This rotation success does not qualify flask manipulation.

Near the body, low modeled closing tilt (including0.082degrees in body85) did
not establish opposing pad contact. body80 showed flask displacement and suspected
rim contact; body85 again showed one pad overlapping the rim; body86 showed a
position/orientation change of the neighbouring upright D-PBS bottle. These events
were recorded through the existing previous-event/movement composition. No closing
command or lift of the flask was executed. Corrections based on ambiguous partial
edges were not reliable shoulder localization and should not be replayed.

body87 raised the empty hand160mm; post-motion images showed it clear of both
objects, with3.05mm native endpoint residual. The new flask remains on the table;
microscope placement and the autonomous imaging cycle remain uncompleted. The
unresolved condition is a visually established pair of opposing body surfaces in
the actual finger gap, with neighbouring-bottle clearance. Do not report a body
width larger than the gripper as measured from these partial-view hypotheses.

body88 public park folded the empty arm clear, preserving the measured wrist as
configured. It reported reached=false and worst joint residual0.0547rad; do not
claim exact zero. No repeated park correction was attempted.
