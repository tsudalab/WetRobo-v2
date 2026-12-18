---
name: molmo-er-route
description: Experimental image-space route proposals with fresh measured endpoints, explicit metric adaptation, and public Cartesian robot preflight. Not a certified grasp skill.
---

# Molmo2-ER route with measured endpoint constraints

Status: **experimental, not certified**, 2026-10-12. Run02 reached three ER-derived
approach points and an added measured-target hover. Run04 subsequently descended
and closed empty, then retreated and reopened. Run05 re-localized and descended,
but the flask moved and no close followed. After a support-plane refusal was
resolved, retreat and full opening completed. Run06's inconsistent neck masks
were improved with reviewed negative SAM points. Fresh run07 approached with a
wide opening and also closed empty; retreat, reopening and full widening then
completed. Run08 reached a reviewed level hover, then descended under an explicit
stationary mask review and closed empty. A small public pointing adjustment
resolved a retreat IK limit; checked retreat and reopening completed.
No pickup or complete successful replay is recorded. This is not a MolmoAct2
joint policy or a completed grasp.

## Intended use and evidence

Use when a visible target and measured jaw can provide endpoints for a 2D route
proposal, with metric geometry supplied independently. The model proposes image
pixels; the adapter supplies height assumptions and any endpoint constraints.
Keep the original response, input image hashes, model revision, prompt, image
rotation/resize conventions, rejected baseline and every override in the record.

Implementation and evidence: [experiment README](../../see/molmo_er_grasp/README.md).
It contains report paths and the model/adapter comparison.
[raw anchored candidate](../../see/molmo_er_grasp/run02_ab_pair/raw_anchored_hover_candidate.json)
records three retained ER intermediate pixels, measured start/grasp, a true
vertical lift and added hover H. H and substituted endpoints are not model output.
That run02 model grasp missed the cap by about 52 pixels and remains rejected.
Run04 raw output matches its newly supplied B exactly; its SAM-annotated control
misses B. The separate [physical endpoint candidate](../../see/molmo_er_grasp/run04_ab_pair/raw_physical_endpoint_candidate.json)
records a searched pointing direction and an intentional jaw offset above the
fixed cap estimate. These physical adjustments are not model predictions.

## Fast start in a new place

1. Read the workspace protocol, current hub notes and `proven/zero_and_lift/SKILL.md`.
   Read runtime arm and camera registry facts: accepted calibration, true vertical,
   gripper/tool geometry and mount, driven joints, opening/empty baseline, workspace
   and load guards. Do not copy this bench's coordinates, joint angles or mount.
2. Inspect live RGB and depth before planning. A recent timestamp with black,
   frozen or occluded RGB is insufficient. Use the member analysis page for all
   reviewed images and refusals. A camera whose calibration is withdrawn must be
   calibrated and independently checked through the hub before metric conversion.
3. Capture a new run with `prepare.py --hub-root ... --arm ... --camera ...
   --object ... --height-m ... --output ...`. It records two distinct images,
   measured jaw, named SAM cap, table plane, calibration and hashes. For transparent
   objects, use the image ray and declared grasp-height plane when depth passes
   through to the table; keep the height an explicit product/task prior unless
   independently measured. Never relabel table depth as measured cap height.
   If a cap mask includes neck, optional `--target-negative-point U V` with
   `--target-point U V` labels a freshly reviewed neck point as excluded in SAM.
   Check full cap coverage and paired repeatability; never copy recorded pixels.
   If the uncalibrated SAM score rejects a visually reviewed cap contour,
   `execute_route.py --target-mask-review ...` offers an explicit stationary
   exception: source PNG/NPZ hashes, arm/camera, unchanged pose, prompt identity
   and review age are bound. Both fresh contours must agree in IoU and center.
   Preserve the subthreshold score and semantic rationale; default unreviewed
   acceptance is unchanged. This review is never reused after motion and does
   not replace target-displacement, pose, path or load checks.
   Optional `--table-point U V` chooses visible bare support from the check's
   fresh raw frame when automatic plane selection is wrong. It preserves the
   support band and margins and fails if the public capability is unavailable.
4. Run the pinned ER image-route workflow from `experiments/molmo2_er_offline/`
   with the new manifest and its measured endpoints. Preserve abstention. If the
   view is unsuitable, a separately validated deterministic staging move may help;
   it is not an ER action and must be followed by a new observation/run. An archived
   positive control may diagnose inference, but its pixels cannot be dispatched.
5. Convert with `lift_route.py`. Review original model pixels, exact cap-mask
   inclusion, metric reprojection, lateral/vertical components and all assumptions.
   The unmodified condition must retain its rejection when the model misses the
   target. If using `anchored_adapter.py`, explicitly name the alternate condition:
   ER intermediate proposals plus measured endpoint constraints. The optional
   `--append-measured-hover-anchor` inserts an adapter point above the measured
   target when the last model intermediate is not aligned for vertical descent.
6. Use `endpoint_probe.py` when orientation or support clearance is unresolved.
   Evaluate actual mounted fingers, closing-axis level, cap fit with paired
   localization jitter, and axial pad-span evidence. A public-API feasible pose
   may still put a finger through the table. An explicit jaw offset changes the
   intended grasp point, not the measured cap or its height plane: never fake a
   new cap height to obtain a convenient ray intersection. Recompute the flange
   offset for the requested orientation and preserve the original candidate.
   Recheck geometry at the actual open gap: run07 demonstrated that widening a
   tilted hand can lower one finger toward the support even when closed geometry
   looks acceptable. A cap-height envelope is an explicit sensitivity assumption,
   not a measured bound; report its fit and the remaining unknown height.
   Inspect transverse tool-x overlap against actual CAD faces as well as closing
   and axial directions. Do not equate a symmetric inferred pad span with the
   actual contact face: run08's flat tip face is asymmetric about the registered
   jaw reference, while a sloped adjacent surface can still provide contact.
   A cap-center test alone neither proves finite contact nor excludes it.
   Intersect each tested height with the saved rays: do not translate the cap
   vertically while preserving its old lateral coordinates. Include housing and
   full-tool support clearance, not only finger height. Level and clearance
   preferences can be compared explicitly; do not mistake a bounded search or
   an arbitrary combined threshold for proof of impossibility.
   `audit_endpoint_visibility.py` predicts tool occlusion on saved side cap masks.
   Partial visible area is neither total blindness nor verified pad visibility.
   Review the annotated source comparison. Check pose via `plan_pose` and the
   current public API, then hub `check_path` and `audit_sweep`. The latter uses
   measured opening, mounted tool vertices, fixed joint 6 and nominal component-wise
   joint segmentation. It does not certify unseen geometry, full-arm/self collision
   or feedback-dependent actual trajectories. Keep numerical residuals and joint
   limits; do not command joints directly. The audited execution contract is one
   `Arm.move_to(..., tolerance_m=.0015, passes=1)` pass with default duration.
7. Execute only the reviewed approach through `execute_route.py`; it defaults to
   dry run and does not close the fingers. Recheck current target and starting jaw
   against the observation before each planned move, then record actual achieved
   jaw and target displacement. Large target shifts invalidate the old goal even
   without a load stop. Lift before lateral movement if near support contact.
8. At the actual pregrasp, run `assess_pregrasp.py --hub-root ... --run-dir ...
   --report-folder ... --candidate ... --step ...` and inspect its two fresh images
   and tool overlay. Candidate and step are optional together; provide them when
   the intended jaw goal differs from cap center. The assessment
   reports conditional cap fit, jaw error, closing-axis tilt and encoder-derived
   gap separately from unknown pad/metrology errors. A fresh raw-image
   `--target-point X Y` may prompt cap SAM before motion if the named finder fails;
   optional `--target-negative-point X Y` can exclude a reviewed neck region.
   Never reuse either point after movement. Occlusion stays unknown. No closure is
   issued by this assessment. An intentional offset can make the old cap-center
   advisory false; read intended-goal error separately. The height and inferred
   pad span remain explicit priors, not an automatic demand for opaque depth.
   `capture_views.py` can add stationary sequential RGB from another view. Record
   timing and joint drift; an uncalibrated/refused camera may support qualitative
   review but cannot provide robot-frame target coordinates.
   `finish_grasp.py` can perform the separately reviewed guarded close and lift;
   its review uses actual image capture time and current arm state, not file
   modification time. Runtime empty-close baseline and an opening increase only
   identify a holding candidate. Inspect fresh post-lift evidence showing the
   object rising before recording grasp success.

Measured timings are partial: run02 raw ER generation took 9.01 seconds; a saved
751-pose articulated sweep took 17.87 seconds after exact four-worker batching.
New-site bring-up time, full task latency and clean replay time are **unmeasured**.
Do not promise these partial times for another camera, model or scene.

## Contact and rejection handling

Apply the operator's explicit target/table-contact policy through the hub; keep
checks for unrelated obstacles and live torque/tracking protection. This bench
reports arm joint torque and gripper opening, not finger pressure. Distinguish
support contact from grasp evidence. Table permission does not make every nearby
unclassified point ignorable.

If a segment-limit rejection occurs after partial movement, read the achieved
state and logs before retrying the same Cartesian goal. Run04 exposed a possible
pre-settling segment target race; the proposed shared-code fix is unapplied.
Do not raise segment limits or replay joints. Resume only through the public API
with current target, pose and path validation; distinguish completed motion from
a later named-target detection failure.

Every geometric rejection must publish and review the saved predicted animation
and exact evidence. Never move hardware to recreate it. A new-frame rejection
supersedes an earlier pass; investigate its actual pixels, point cloud, support
classification and tool overlay. Describe predictions as predictions, not robot
video or physics simulation. If closure is empty, lift before reopening near the
table, then re-localize; do not replay a stale target.

If retreat stalls numerically at an orientation limit without a load fault,
`probe_retreat.py` can inspect nearby public pointing directions without moving.
Keep the goal as current measured jaw plus true-up displacement, recompute its
flange offset for each direction, then check the complete rotating path. The
optional `finish_grasp.py --axis` expresses that retreat through the public API;
it does not command roll or replay joints. Distinguish IK refusal from collision.

When support contact is permitted but a retreat is refused, project the exact
saved blocker and compare all plausible support planes. Run05 selected a small
elevated patch while retaining the bench as an obstacle; another plane in that
same frame explained the blocker within the existing exclusion band. Use
`diagnose_refusal.py`; its optional archived target is only a labelled historical
reference, never the current cap. A counterfactual on an already filtered cloud
does not replace a complete new path check. Resolve the surface selection rather
than silently widening margins or excluding unrelated points.
The optional public `table_point` selection now supports choosing the visible
bench from the same check frame; select a fresh point, never copy a recorded one.
It preserves the support band and margin and still requires a complete check.

Target shifts can occur without a torque trip. Current public `Arm.move_to` has
no cancel-event argument; a one-shot `stop_arm` hold is not a latched cancellation
of the continuing stream. The proposed background visual guard with a latched
fault propagated through the kit's observation hook is unimplemented. Do not
claim continuous visual stopping or build a one-shot watcher as its substitute.
Existing live torque/tracking guards still apply.

## What depends on this bench

Current evidence uses one accepted side camera and the runtime stock Piper tool
model. The arm registry currently excludes joint 6 from driven joints and calls it
welded; physical fixation has not been independently verified. The new public
`plan_tool_roll`/`roll_tool` adapter requires verified joint-6 capability and limits;
it does not change either registration. The implementation must be audited for a
different API or driven-joint layout. Raw/90-degree display transforms are currently
supported, not every camera orientation. The 23.1 mm cap diameter is a VIOLAMO T25
product prior. The archived manufacturer drawing labels 23.1 mm cap diameter
and 25.9 mm body thickness, with dimensions not guaranteed; see
`see/molmo_er_grasp/violamo_reference.json` and its PDF. Neither measures
live cap-center height. The 15 mm height used in these trials remains a hypothesis
distinct from the user's approximate whole-flask size. Replace these priors for
another object and do not turn a drawing dimension into a runtime height claim.

Latest documented checkpoint: run07's cap-only SAM came after saved negative-point
refinement reduced paired target spread to 1.054 mm; the subsequent fresh run07
pair was 0.720 mm. These measure repeatability, not absolute localization accuracy.
Hover reached 3.158 mm jaw error and descent 2.771 mm, but the cap was occluded
in both preclose frames. Closure was **EMPTY**, ratio 0.0014286 at the runtime
empty baseline. A 49.285 mm guarded empty-hand retreat completed without a load
fault, followed by reopening and full widening. Numerical jaw accuracy was to
the earlier assumed-height target, not a freshly measured cap-to-pad gap.

The actual saved wide-open pose predicts the lowest finger 4.039 mm below support
at 5.473° closing-axis tilt, compared with 0.689 mm below when closed. This model
result motivates more level, support-clear open geometry; it does not prove
physical penetration or uniquely explain the miss. Allowed table contact does
not mean a light target cannot move without tripping the load guard.

Run07's transform audit found no affine or axial-offset convention error. Stored
rotation is rigid to rounding; inverse-versus-transpose changes the lifted target
by only 0.000016 mm. Algebraic agreement is not calibration proof. The remaining
height sensitivity is large: 1 mm assumed cap-height change produces 2.207 mm
lateral target change in this view. All 30/34 saved cap depth cells lie within
−0.484 to +0.505 mm of the selected bench; central/eroded masks contain no hidden
10–40 mm cap returns. These frames cannot measure the live cap height. Keep that
uncertainty explicit rather than taking table returns as a zero-height cap.

`run08_level` compares more level closing directions, explicit jaw offsets and
a declared height envelope with unchanged nominal target. The selected down-axis
candidate predicts support-clear full-tool geometry and partial side cap visibility;
the measured hover reached 3.621 mm jaw error and 1.3° axis error without a load
fault. An initial uncertain-SAM attempt did not dispatch; after explicit contour
review, descent executed but retained a 10.538 mm jaw-goal error and an occluded
cap. Closing-axis tilt was 0.1529°; the separately reviewed closure was EMPTY.
A fixed-orientation retreat failed IK at the joint-5 limit before motion; a
nearby public pointing direction then achieved 48.366 mm upward retreat with
1.887 mm lateral displacement and no load fault. Reopening followed the lift.
See the README for bounded-search results and threshold tradeoffs; they are
predictions, not physical visibility/contact certification. A wider opening
alone failed in run07 and is not a proven correction. Relevant saved audits and
tests are linked in the README: six support-selection tests, 28 reviewed-mask/
assessment/pose/resume tests, two retreat-goal tests and two native-depth audit
tests passed. An oblique auxiliary RGB view was proposed to show cap and inner
pads, then deferred after the operator confirmed actual flask contact and asked
to retain this approach while correcting the closing direction.
The full experiment suite passed 71 tests. Final stationary camera/state evidence
is in `run08_level/final_views/report.json`; read the newer run09 evidence first.
These failures do not prove a calibration fault. Read newer execution
reports before resuming; never infer current arm state from this checkpoint.

Run09 records the operator-confirmed contact in `operator_correction.json`.
The fresh side image puts the projected closing direction within 6.36 degrees
of the flask's long axis. Under the explicitly assumed table-parallel flask
axis, `derive_tool_roll.py` gives equivalent current-pose mounted-z rotations of
−83.49 or +96.51 degrees, with a minimum 5.23-degree direction residual because
the current tool axis is tilted. At the saved prior-close pose the candidates
are −83.51 or +96.49 degrees with a 0.93-degree residual. These are geometric
hypotheses, not executable clearance or actuator certificates. Preserve the
successful approach, recompute the roll at the intended alignment pose, and
align while clear of the target before returning to grasp height.

`see/molmo_er_grasp/roll_api/` contains the guarded public roll adapter,
reviewable hub patch, tests, capability/limit prerequisites and offline FK audit.
It preserves the jaw point in the runtime FK model, sweeps the mounted mesh,
retains lease/torque/tracking guards, and validates joint-6 response, full
orientation and jaw position after each segment. Those additional checks use
encoder/FK feedback after each segment, not independent vision or 30 Hz per-joint
stopping. Physical joint-6 operation has not been attempted or established here.

Run10 supersedes that hardware checkpoint. A scoped +0.05-rad trial measured
+0.0445931 rad on q6 alone, retained afterward, contradicting literal welding.
The user's requested internal correction is now implemented in `roll_tool`:
recompute remaining rotation from measured feedback; recheck stale geometry;
use a bounded, freshly checked backoff/reapproach for deadband tails; stop on
wrong direction, weak progress, inconsistent held pose, native guard fault or
budget exhaustion. It does not change gains or skip geometry. Endpoint angular
accuracy is consistently 0.5 degrees; response/pose safety and task endpoint
accuracy are separate. The exact-distance optimization preserves all distinct
unrounded vertices and the true nearest vertex/cloud distance.

One real alignment call demonstrated internal continuation after 4.021 degrees
of motion with a large remaining error. Its second segment moved only 0.312
degrees for about 7.665 degrees commanded, so the API stopped for insufficient
progress. Later retained motion was 3.9849 degrees for the whole call; q6 settled
at -0.93555 rad. Joint-6 peak load was 1.6418 Nm, no native guard tripped, other
joints were unchanged, and the flask remained on the table. Preserve the stopped
state and investigate wrist response before another positive roll. The cause
is unresolved, not a proven fixed joint or model limit. Current profile was
restored after scoped experiments; global driven-joint enablement would also
alter zero/home behavior and is not established by these trials. See Run10's
feedback summary and fresh final views; 64 offline roll API tests passed.

Run11 tests the operator's opposite-direction hypothesis: -2.8648 degrees
requested, -2.2718 retained, other joints unchanged, peak q6 torque 0.14185 Nm.
The API made two checked backoff/reapproach corrections before stopping for lack
of further improvement at a 0.5930-degree residual. Reverse motion over this
small interval is confirmed; full reverse range and the physical/controller
cause of positive-direction stalling remain unknown. No native guard or
geometric check refused. Use fresh state; final saved q6=-0.9752 rad is evidence,
never a coordinate to replay. See run11_reverse/published.json and after views.

Run12 then achieved the explicitly bounded -45-degree partial alignment: measured
-44.501 degrees, endpoint error 0.499 degrees, peak q6 load 0.27124 Nm. Two internal
correction cycles completed successfully; no native faults, torque strikes, or
geometric refusals occurred. Other joints remained unchanged and the scoped
profile was restored. The flask remained on the table. Reverse motion over this
larger interval is proven in this pose; the cause of positive stalling is still
unknown. The remaining image-derived roll is about -34.884 degrees and cannot be
completed at this pointing direction within the conservative q6 bounds. Plan a
coupled pointing change from fresh measurements before any additional reach.

Run12 continuation did that: an additional reverse roll retained 14.026 degrees
(tail correction stopped without sufficient progress), followed by a checked
public pointing adjustment near the current jaw point. Estimated planar closing
misalignment fell to 0.839 degrees; full 3D error remains 6.691 degrees, with
6.639-degree closing-axis tilt. Jaw drift was 5.098 mm. Total retained reverse
roll was 58.527 degrees. All conservative joint ranges remained enforced; no
geometric refusal or native fault occurred. Orientation is estimated from measured
FK plus a manually annotated planar flask axis. Inspect fresh views and remeasure
the target before descent; do not reuse the old jaw position or count alignment
as a grasp. Actual four-checkpoint GIF and metrics: run12_reverse_range/alignment_sequence.json.

Run13 used that alignment: widened empty jaws at a fresh measured hover (lowest
tool vertex 59.67 mm above support), actual gap55.5 mm; SAM relocalization passed,
then the public API partially descended under table/target contact policy.
The native no-tracking guard stopped the final segment, which requested about
29.34 mrad at joint4 with no measured movement. This was not a geometric refusal
or contact-load stop. No closure was attempted. A same-plane fresh two-frame
measurement found target displacement19.73 mm, repeatability allowance1.86 mm,
exceeding the10 mm replan threshold. The old target is invalid. A new measured
goal and lift50mm/translate/descend intent were recorded, explicitly not authorized
for dispatch while the controller-response cause remains unresolved. See
run13_aligned_grasp/new_target_intent.json and target_after_stop/report.json.
The saved no_tracking_diagnostic.json found all six encoders exactly constant
for102 monitored samples/3.37s in the final correction while torque changed.
The sent joint4 command reached28.75mrad; planned endpoint was29.34mrad. CAN was
up, but current getters expose no motor-enable/control-mode/readiness flags.
This does not identify a mechanical stop, static friction, mode mismatch or
stalled angle feedback. Do not infer readiness from CAN connectivity alone.

Run14 tested the operator's suggestion to close in place: fresh side/overhead
views showed the cap near the inter-finger gap, so the previous blanket decision
to defer closure after an arm-tracking stop was set aside for gripper-only action.
Public grip(0) ran under the close-phase load guard with the measured arm target
held. It closed empty: settled ratio0.00714 (~0.5mm gap), versus empty baseline
0.0014; flask still on table in fresh images. No load fault occurred. The immediate
grip result transiently reported ratio0.6086/holding=true during closing, but the
subsequent reading and later settled views disproved a grasp. Never use that
transient return as success. Arm joint4 also settled by about20mrad (~3mm flange
change); no Cartesian reach was commanded. A post-close cap segmentation scored
0.642 under occlusion, so additional target displacement remains unmeasured and
the prior goal must not be replayed. Jaws remain closed; lift before reopening
near the flask. Evidence: run14_close_in_place/ and the linked close report.

The operator requested about one second for closing. The public API now supports
`arm.grip(0, duration_s=1.0)` and the flask close adapter requests it by default.
This ramps the opening command over elapsed time and observes the full settling
budget before returning a holding candidate. Torque, tracking, workspace, lease,
stop and contact-load checks remain active. Ten independent timed-grip tests,
seven flask-task tests and a hardware-free public dispatch check passed. Actual
physical closing duration remains unmeasured; validate it at the next grasp,
after fresh localization and appropriate fingertip-height correction. See
see/molmo_er_grasp/timed_grip_api/README.md. Do not reopen in place just
to demonstrate the new API while the closed fingers are near the flask.

Run15 physically tested timed closure after a 47.8 mm measured retreat, reopening,
fresh cap localization and guarded descent. Ramp duration1.004687s,28 commands,
max command gap38.93ms;90% observed encoder travel reached in0.8367–0.8746s.
No native motion/contact fault occurred. Final aperture0.5mm and fresh side/overhead
views confirmed empty closure. The cap appears below/beyond the closed tips:
height and along-finger offset remain hypotheses, not measured errors. Removing
the former +6mm jaw offset is an untested next candidate, not an executed fix.

Run15 also isolated false geometry blockers from missing robot-self segmentation.
Whole-gripper retrieval averages exemplar embeddings and omitted one finger;
adding whole-gripper examples did not fix this and those two trial examples were
removed again. A separately reviewed `gripper_finger` label works independently;
`execute_route.py --include-gripper-fingers` includes it in geometry. Still inspect
its mask, since a named match is not a guarantee. The passing translated path's
extra articulated audit retained2 phantom/self-depth pixels in the visible empty
finger gap. An explicit exact-hash/pixel visual review removed only those2 from
that audit; all remaining cloud points cleared23.62mm versus required21.22mm.
`execute_reviewed_sweep.py` preserved the original rejection and every native
guard, required unchanged pose/opening plus fresh scene/target review, then
descended. This is a contextual reviewed correction, not a general permission
to ignore failed geometry. Post-close retreat was refused by a new extra sweep
before dispatch; its review does not inherit the prior2-pixel exception. Current
jaws remain closed near the flask. Evidence: run15_timed_grasp/; actual closure
video: closure_clip/report.json. No new target is authorized by the uncertain
post-descent SAM score0.838; further reaches require fresh localization.

No completed grasp or certified replay is claimed. After a full successful task,
test from a fresh start and with the object moved, document measured timing and
failure recovery, then use the normal lab submission/replay process.
