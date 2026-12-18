---
name: microscope-imaging-cycle
description: Commission a culture-flask microscopy cycle with measured stage localization, deterministic pose replay, PC imaging completion, and fixed tabletop unloading. Current implementation contains commissioning diagnostics; full autonomous transfer is not yet proven.
---

# Microscope imaging cycle

Status 2026-11-07: commissioning in progress. No complete autonomous sample cycle
has been executed. The coordinator below has offline coverage but no commissioned
site binding; do not treat the diagnostics or synthetic tests as physical success.

## Current state and next commissioning step

**2026-12-06 stage-to-table attempt failed.** The old stopped-arm poses below
are historical: arm1 and arm2 were folded and released. The target remains flat
on the stage, shifted away from the arms behind the column. Re-localize it for
any new task. No successful stage-removal approach was found.

## Hindsight

### 2026-12-06 — flask_stage_to_table_1, no pickup

Start with current images of opposing body-wall contact surfaces, actual finger
travel and the route for the entire housing. Targeting the exposed body-end
centre and extending side insertions pushed the flask farther behind the column.
A point on the end face did not define a grasp. Re-localize the displaced target
and change approach geometry instead of replaying these coordinates.

Arm1's dry plans had large residuals; its preliminary home visit was unnecessary.
Preview from current state before choosing an arm or visiting home. Arm2 reached
the standoff, but its physical finger opening disagreed with the mounted-axis
model. A roll near the stage met firm rise; alignment after withdrawal completed.
Align in observed free space, then approach at the selected orientation. Camera
calibration passed and was not changed.

The angled close was empty despite a positive contact review. A later advance
met firm resistance near the microscope; exact contact identity was uncertain.
Projection overlap and a valid plan did not establish opposing contact. Keep
close and lift separate, review aperture and images, and do not use pressing to
force an ordinary reach past optics or column. No lift followed the empty close.
The target ended farther behind the column, with its cap overhanging the far side.

Timed grip failed on a missing arm2 load record; ordinary public grip worked.
Both public park calls left visibly folded arms but returned `reached=false`
with about 0.054 rad residual. Both leases were released. No tabletop destination
was reached. Final visible cap-surface head depth in arm1 was approximately
[0.750, 0.502, 0.353] m, not a reusable pose or object centre. Phone5 mostly
obscured the target. Small microscope displacement cannot be ruled out.

Records: `run_stage_to_table_1/RESULT.json`, its before/after URLs and phase
receipts. Existing `carry/right-bottle-from-reviewed-cap` phases were used;
its Hindsight explains the default changes and earlier-reflection review.
This failure does not certify the coordinator or the grasp review.

## Historical commissioning records

**Horizontal recovery preview52, 2026-11-10: NO motion.** Fresh views44 show
unchanged stopped arm and microscope. A40mm horizontal negative-robot-x
retreat45 is reachable, but the configured home endpoint fails the requested
50mm clearance regardless of approach order. Fresh black-stage samples50
are19.1/22.3/22.8mm from production arm CAD at home; cable at its edge13.2mm.
Current pose is also inside50mm of the plate. Operator's requirement to move
only when every segment keeps the margin therefore prevents dispatch.
Report identifies arm-facing black stage plate and the cable at its edge;
operator offered to move the microscope if no safe route is available.

Correspondence correction: original RS pixel[128,289], previously labelled
stage edge in37/43, lies on the grey cable crossing that edge. New raw plate
pixels[148,291],[160,295],[170,296] were selected on an enlarged original and
all returned valid fresh depth. Original numerical near-pass remains surface
evidence, but is cable-at-stage evidence. See
`microscope/microscope_imaging_20261110/retreat52-decision.json`. No home
success, actuator command or promotion. Microscopy remains paused.

**Overhead escape preview43, 2026-11-10: NO motion.** Operator authorized a
freshly measured overhead route while leaving microscope in place, with stop
on inadequate margin or rising load. Fresh side/RealSense checks passed at
0.64/0.98deg. Near-top column samples measure about371–390mm above tabletop.
A400mm straight-up candidate with40native waypoints was sampled over the
whole production arm/tool meshes. At about80mm upward travel a CAD vertex
comes17.7mm from the independently measured stage-edge point, versus the
explicit50mm preview margin. The tool is still below the column top there.
No lift/crossing/home was dispatched. Fresh structural reconstruction also
contains visibly incorrect part fits and is not collision authority. See
`microscope/microscope_imaging_20261110/overhead43-decision.json` for measured
points, source images, whole-arm preview and limitations. Arm remains in
stop34 pose, empty/open; released flask remains on table. Stop/report condition
applied; imaging stays paused. No physical recovery success or promotion.

**Final safety stop34, 2026-11-10:** the flask is independently released flat
on the tabletop and the empty100mm retreat33 succeeded. Native `go_home()`
then brought the empty gripper to the relocated microscope stage side. Wrist
motion stalled with observed torque-2.945Nm; its final receipt returned
`reached=false`, worst driven-joint error0.4812rad. A public stop was issued
and confirmed at q[-0.00216,1.58631,-0.56468,0.01033,-0.41109,-1.12476],
open ratio0.9914. Home is NOT complete. Do not retry home/zero/reset or other
microscope-area motion until this obstruction is resolved. The requested
no-microscope-approach constraint was not satisfied by the native home route;
do not assume a fixed home command avoids a relocated fixture.
See `microscope/microscope_imaging_20261110/recovery-summary.json` and
`home34/report.json`. No promotion of the home adapter follows this failure.

**Operator recovery, 2026-11-10, supersedes the holds below:** the operator
physically moved the microscope back/right, leaving the cap-held flask free.
All old microscope poses/models are stale; do not approach it or restart
microscopy until the operator restarts that work. This human intervention,
not autonomous stage disengagement, resolved the stage-edge resistance.
Free-space carry16 and lowered carry21 cleared the fixture. Attempts to make
the flask stand upright were unnecessary: the operator subsequently clarified
that its normal supported attitude is flat on the broad face.

Flat-placement descents30/31 measured51.25mm and13.19mm without a detected
load event. The second automatically fitted support-plane height contradicted
the images and was not used as support evidence. Fresh head/side/RealSense
images showed broad-face tabletop support; release32 opened the gripper from
0.3871 to0.9914. Empty vertical retreat33 left the flask independently resting
flat on bare tabletop, visibly clear of the fingers and other flask. The
recovery record and final home evidence are under
`microscope/microscope_imaging_20261110/`. The full imaging cycle remains
uncommissioned and paused. Historical stops/lifts below remain evidence and
must not be interpreted as the current held-object state.

**Latest lift-first recovery stop12, 2026-11-10:** operator identified flask
bottom contact with the plate and requested about10mm up before withdrawing.
Native level-jaw lifts06/07 and fixed-attitude lifts09/11 all completed without
sustained load warnings, but measured lift was much smaller than commanded.
Fresh geometry10 measured about5mm jaw rise from05; full10mm bottom clearance
was not established. First lift06 model closing tilt peaked6.116deg and ended
2.123deg;07 ended2.213deg. Exact levelness was not achieved. Fixed-attitude
09/11 returned rotation residual1.287/1.344deg and flange endpoint residual
7.04/8.70mm. Fresh images suggested underside separation, permitting the
operator-authorized reverse route with stop-on-resistance still active.

Withdrawal12 stopped on sustained joint5 load rise0.689Nm versus0.620Nm,
base0.598Nm versus0.580Nm; joint5 peak0.708Nm. Public stop followed. The flask
remains cap-held at0.3729 near the stage, final captured flange
[0.2212,-0.1508,1.1453]m. No further motion, release, safe-place carry or home.
Do not treat this as successful recovery or a measured snag. Evidence is in
`microscope/microscope_imaging_20261110/withdraw12-raised/`; event-only review
uses `withdraw12-event-review.json`. Operator stop-on-resistance instruction
applies again; full microscope objective remains incomplete.

**Latest recovery stop, 2026-11-10:** the operator inspected the flask and
confirmed slight stage contact without being caught. They authorized normal
reverse withdrawal, held and level, then a safe destination and home, explicitly
requiring stop/report if anything resisted. Fresh recovery01 showed cap grip
0.3729; side/RealSense registrations passed. A new own lease used reset=false
because the flask was still held beside the stage. Recovery04 attempted100mm
opposite insertion138's measured route direction, with native level-closing,
held wrist and aperture monitoring. It stopped on sustained joint5 load rise
0.640Nm versus the existing0.620Nm warning threshold (peak0.646Nm). Net flange
movement was only about2mm. Public stop followed, with no retry/open/home.
Fresh images still show the cap-held flask at the stage. Resistance identity
is unresolved; the withdrawal did not succeed and continuous levelness is not
verified. The operator's conditional stop instruction now applies.

Evidence: `microscope/microscope_imaging_20261110/recovery04-withdraw/` and
`recovery04-event-review.json`. Existing `reviewed_vertical_move --stop-on-contact`
forwards the explicit choice through `move_path_and_capture` to
`Arm.tabletop_contact(..., stop_on_contact=True)`. This extends the existing
load detector; default monitoring still only warns. Three offline tests and
the live interrupted withdrawal confirm stop behavior, not successful recovery.
No promotion or complete microscopy-cycle claim follows this failed withdrawal.

**Latest safety hold166/167:**165's attempted edge approach (10mm lift,110mm
outward,25mm lower) displaced the microscope. Stop issued at1794023342; no
subsequent motion or opening. Existing fixture-image comparison167 matched the
base at[9,-1]pixels, score0.9754, while the bottle reference stayed[0,0],score0.9983,
with unchanged intrinsics. Upper barrel match[8,-1]pixels was less certain,
score0.8737. This is image displacement, not a measured metric3cm change. The
old stage localization is no longer a current reference.165 peak load rises
were2.267Nm at base and1.806Nm at wrist bend; model closing tilt peaked5.654deg
and ended4.840deg, violating the requested level-jaw behavior.166 confirms the
small flask remains cap-held at0.3757. Tool/stage engagement and independent
flask support remain unresolved. No imaging request has been sent.

163 had completed without a load warning, model closing tilt max0.203deg/final
0.032deg, but lowered only about5mm for15mm requested. Enlarged RS image showed
distal fingers reaching the stage before the tilted flask. The attempted small
lift before165 withdrawal did not establish clearance: do not reuse that route
or treat an unverified commanded lift as physical separation. No original task
completion, supported stage release or autonomous cycle is claimed.

**Recovery continuation154–163:** fresh154 identified downward room below the
held flask, with its upper edge immediately beneath the optical barrel. Straight
flange descents156/157 lowered the arm without load warnings, increasing visible
optic clearance. Held-wrist readback nevertheless drifted; free-wrist downward
previews158/159 were not dispatched because they extended negative wrist travel.
Fixed-flange pitch161 used native level closing, reached wrist-2.0237rad inward,
had no load warning, and ended0.146deg model closing tilt.163 dispatches a15mm
settling descent with small further pitch correction; resolve its receipt before
continuing. No support, release or imaging is yet established.

**Earlier safety hold153:** stop_arm at1794022585 followed152's outward/down
reposition. Base/wrist load rises peaked1.322/.760/.852Nm (joints1/5/6); measured
q6 changed from commanded-1.9481 to-2.0375rad after hold. Actual motion did not
follow the requested descent. Fresh153 shows the small flask still cap-held,
ratio0.3757, tilted over stage near the optical barrel. Contact/obstruction
identity is unresolved. No release, reset, park or imaging followed the stop.
Resolve this safety condition before another physical attempt. This is not a
request for flask separation or stage measurements from the operator.

148's outward withdrawal retained the sample;149 exercised existing
`capture_and_mark_event(..., regions={camera: normalized_box})` on real images.
It replaces separate archival cropping and MCP mark_event calls. Eight offline
tests pass; commit e3922880 and promotion20261107-labowner-fc7eb1 document that
reuse. Its success event labels withdrawal only, not microscopy completion.

The existing hub contact-search now accepts optional native `level_closing`;
`contact/contact_seek/run.py --level-config ...` forwards it. It imports
Arm.plan_path and the native waypoint sampler and retains the existing signed
load detector.19 offline tests plus15 subtests pass.147 stopped after2.497mm;
150 with the existing motion-gain baseline stopped after2.886mm. Both events
relaxed after hold with pose changes, leaving support unresolved.146 made no
motion because a chosen depth pixel was not on a large plane. These trials do
not qualify a supported placement or autonomous imaging backend. Runtime diff
is retained in `contact/contact_seek/level-closing-contact.patch`.

The current run is `microscope/microscope_imaging_20261107/`; the October28
poses below are historical, not current targets. Cap126/127 regrasp and real lift
succeeded after table release95/96 and broad-face reorientation102. Return129
restored the initially measured flange position in one public path call; it did
not restore the initial orientation. The small flask is now held over the stage
after insertion138, with ratio0.3757. Independent support, illuminated centring,
release and imaging are not established. Stage139 commanded15mm descent but
actual jaw height decreased only about1.2mm; this is not support evidence.
Pitch previews140/141 did not achieve the requested steep attitude. Stage142
dispatches the smaller reachable held-wrist pitch; resolve its receipt and actual
images before continuing. The large flask remains on the table. No imaging request
has been sent. The arm keeps its own lease and the requested level-closing
objective. Read current feedback and receipts rather than acquiring/resetting.

Read load evidence from `RUN/move/move/report.json.contact_load`, not an absent
field in the outer motion result. Insertion138 reported a base-joint load warning
(peak rise1.146Nm); its model closing tilt peaked3.268deg and ended0.567deg.
Stage139 had no load warning and ended0.128deg model tilt. Neither load absence
nor overlap in the head image proves independent support. Stage132 transient
model tilt6.080deg remains a task shortfall despite later correction.

Current observation calls use `capture_views.capture_and_grasp_target` (CLI
`--tool-geometry`), composing native multicamera capture and current jaw/tip
geometry. Observation74 completed in2.60098s on the held flask; two offline
tests passed and promotion20261107-labowner-e48f55 put the extension in shared/.
The capture and geometry timestamps are distinct, and neither certifies a grasp.
Previews75–79 did not move the arm. The side close-up shows the flask body hanging
at an angle to the tool axis; do not infer its broad-face orientation from the
tool axis alone. Free-wrist preview78 also exceeded the separate roll-command
interval, so it was not dispatched. Clear80 uses the existing held-wrist level
path to move90mm outward from the measured stage edge, without releasing.
Clear80 completed; observation81 confirms the small flask still held at ratio
0.3543, jaw approximately[0.2700,-0.1687,1.1357]m. These are run observations,
not replay defaults. Encoder/model tilt max2.8778deg/final1.9383deg; no load fault
was reported. Upward-pointing previews82/83 also made no motion: large pointing
residuals and, for free-wrist83, travel beyond the separate roll interval remain
unresolved. Stage placement, support, release and imaging remain unverified.

Face87 changes the next action: two reviewed body-edge directions from accepted
side/RealSense cameras estimated a70.17deg broad-face tilt. Comparing the face
with captured native closing-axis geometry gave46.11deg between closing line
and face plane. Under a rigid attachment, that invariant angle is also the
minimum achievable face tilt while keeping the closing line horizontal. It is
a coarse manual-image hypothesis, not precise metrology or a new motion guard.
Repeated tool-pointing changes cannot solve an incompatible rigid grasp. Regrasp
the body with the closing line in the broad-face plane instead. The existing
`review_body_vertical.py --second-lines ... --compare-closing` now composes its
two-direction face reconstruction with native tool geometry and the existing
`face_plane.line_plane_angle` function; three offline tests passed.

Regrasp90 selected clear tabletop from fresh retained RealSense depth, away from
the microscope, bottle and tray. Regrasp91 preview used measured support plus
explicit200mm/60mm jaw-height hypotheses. Regrasp-hover92 dispatches that route
with the original held-wrist level objective, without opening. Read its actual
receipt and inspect support before lowering/releasing; the target is not a saved
pose for another scene. This is regrasp commissioning, not completed imaging.

Actual regrasp placement:92 transferred the held sample to a60mm jaw-height
hover over measured tabletop90;93 descended35mm and94 another11mm. Fresh images
supported a narrow-edge tabletop contact review. TopGrasp.release_support95
opened20percent of remaining travel, ratio0.3543 to0.4757. The existing native
path96 completed opening and raised120mm; the flask stayed independently on the
table. It was still on an edge, so no broad-face or stage placement was claimed.

Nudge97 was a read-only preview and was not executed: its30mm height hypothesis
projected behind the actual upper edge. Two-view upper-edge98 had12.78mm ray
disagreement and remains unusable for precise contact. A separately reviewed
coarse stand-off99 placed the closed tool beside the visible upper side. The
60mm+x nudge100 turned the flask on its edge (event recorded); forward+x101 slid
it without laying it flat. Nudge-roll102 combined20mm+x,30mm foreground translation
and20mm descent with an80mm retreat in one native level path. Fresh head/RealSense
images show the flask broad-face down after the hand cleared. The intentional
tip was marked at1794018786.0384. No load fault was reported;102 measured/model
closing tilt max0.5409deg/final0.1591deg. These are run inputs, not portable defaults.

Next: relocalize the moved flat flask from current images, select a grasp whose
closing line lies in its broad-face plane, and preview the source/destination
attitudes together before closing. Existing paired_reach/level_destination and
native level paths should be reused. Do not reuse the old cap coordinates, assume
a top-down grasp has a reachable flat stage pose, or infer payload orientation
from tool_axis alone. The full deterministic cycle backend remains uncommissioned.

Continuation105–116:105 paired source/stage preview had differing actual pitch;
106/107 free-wrist hover previews made no motion.106 selected a wrist excursion
to-3rad;107 had large branch changes. Held-wrist108 reached an oblique empty hover
(maximum model closing tilt1.582deg), and110 opened/approached the flat body
(0.674deg).111's25mm lateral correction went the wrong image direction;112
reversed it with a60mm hop and visibly displaced the flask. The displacement was
marked; body104 coordinates are now stale.113 commanded15mm descent but actual
jaw feedback did not descend; do not infer tabletop support from that stall.
114's stationary body close was empty at0.0029, confirmed by images; no lift.
The reused TopGrasp continuation115 failed before motion because its Python API
was incorrectly given JSON path strings instead of waypoint arrays and
`level_closing` mapping.116 uses the existing CLI to load those values and
retreat60mm with the empty hand closed; inspect its receipt before continuing.
Next localize the actual visible closed fingertip and target in the same current
RGB-D frame rather than trusting the model jaw or the stale target. The current
oblique orientation is outside the earlier down-pointing empirical map's scope.

116 completed the empty60mm retreat: model closing tilt max0.637deg/final0.023deg,
ratio0.0014.117 measured opaque closed-pad and cap depth in the same retained
RealSense frame.118 then reused measured-relative motion, but the transparent
body centre ray intersected a10mm-above-floor hypothesis far behind the sample:
derived translation[0.0124,-0.1252,0.0184]m. This target was wrong. A stop was
issued, but118 had already finished; do not resume or repeat that route. Fresh
118 images show the hand empty/open and flask flat on the table; no load fault
was reported. Actual flange[0.3026,-0.0917,0.8214]m, ratio0.9771, model closing
tilt max0.657deg/final0.490deg. Stop held that measured state. A grazing image
ray and guessed transparent-body height can shift the inferred target by many
centimetres even when the floor measurement is sound. Use opaque cap and actual
pad depth next; inspect the derived displacement before any new dispatch. This
is an interpretation repair, not a new motion guard or calibration change.

Read-only cap120 uses retained118 RealSense RGB-D and cap119-points.json to
sample the opaque cap and two presumed open-pad surfaces. Inspect their overlay
and depth identity before using the difference.119 itself failed before producing
a report (missing selection file on first attempt; existing output on retry).
No movement was made after the stop. Final118 image is
http://100.64.0.1:8090/analysis/labowner/snapshot-1794020069259069788.png .

Fresh121/122 reviewed opaque finger patches and cap depth, replacing the grazing
transparent-body projection.123 preview/124 execution used observed pad mean,
50mm lift and30mm cap hover;125 descended30mm. Cap126 closed at0.3757 and127
lifted60mm; head/RealSense confirmed the whole flask rose, with broad face
approximately level. Reused TopGrasp continuation accepts waypoint arrays and
`level_closing` mapping directly; this corrected the115 API handoff error.
Return129 used one native path to the measured initial flange position; actual
[0.3058,0.1141,0.8971]m (about1.46mm residual), aperture0.3757, model jaw tilt
max0.809deg/final0.037deg. This restored initial position, not initial full
orientation: native pointing pitched the body upward by roughly35deg.

Held130's selected short edges were subsequently judged to span the narrow
side/thickness, not the broad face. Do not use its88.996deg face tilt or82.594deg
line-plane angle as a broad-face diagnostic; see held130-face-review.json.
Stage131 preview/132 execution moved to a jaw hover100mm outside measured71
front edge and50mm above its plane. Flask retained0.3757 and appeared closer to
level in the new images.132 model jaw tilt peaked6.080deg/final4.291deg, a real
shortfall of the requested horizontal-jaw behavior, recorded as an event.
Stage133 preview brings the wrist bend inward and targets40mm outside that edge,
30mm above stage.134 executes with existing approach-load monitoring; resolve
its live receipt and real imagery before any insertion/release. No imaging yet.

Fresh side/RealSense cap rays guided the initial approach; contact-pose01
displaced the flask without a load fault. Withdrawal and current-image
correction followed. Full-rotation local-map01 stopped on wrist torque and
violated the level objective; relevel01 recovered to0.556deg encoder/model tilt.
The level-closing local-map02/03 evidence and its limitations are recorded in
empirical-image-calibration. Hover correction04, descent05, pregrasp07 and hop08
completed through existing native level paths. They are supervised approaches,
not reusable placement poses or successful grasps.

Close09 used `TopGrasp.close_with_evidence` with a truthful negative far-finger
review and an explicit stationary trial. The public close reported `closed on
nothing`, ratio0.0014. The same existing continuation API performed recovery10:
rise30mm and reopen, with model tilt maximum0.155deg. Actual post-recovery
images showed the flask shifted/rotated; a collision event was recorded and
the old cap selections were invalidated. The flask is still on the table.
Near-map11 completed after a reviewed resume: held-out0.766px, actual image-goal
error1.968px, measured-feedback prediction1.284px. It meets the original local
image criterion, not a grasp criterion. Do not call a width reading or projected
overlap a grasp. Later cap-hover12 and descent13/14 also ended in an empty
close15 (ratio0.0014); recovery16 raised the empty hand80mm and reopened it.

Stationary finger-measure17 reused `calibrate_mount_run.record_mount` with zero
wrist turns and `record=False`. Its open/closed frames distinguish the moving
pads; the single-pose30deg mounting estimate was not adopted over the existing
42.104deg record. Feedback drift during the measurement was0.00382rad.
The existing `triangulate_reviewed_point.py` now accepts `--mount-record` and an
explicit `--mount-frame-index` to read these saved RGB-D arrays without another
motion or capture. Nine offline composition tests passed. Closed-frame fingertip
and cap ray residuals were1.532mm and0.837mm respectively; these are ray agreement,
not proof of correct landmark identity or physical accuracy. The selected tip
was18.4mm behind its model position along robot x.

Observed-approach18 used that relative-point hypothesis and a20mm hover, followed
by descent19; maximum encoder/model closing tilts were0.576deg and0.756deg.
Descent19 shifted the cap slightly without a load fault; a collision event was
recorded. Close20 remained empty at0.0014. Thus the observed-tip hypothesis did
not resolve the grasp; do not repeat these coordinates or infer attachment from
projected overlap. Its existing TopGrasp continuation completed empty-recovery21:
rise50mm along runtime vertical, then reopen to0.99. The post-recovery images
show the empty hand above the flask, which remains on the table. Maximum
encoder/model closing tilt was0.620deg, final0.046deg; no load fault was reported.
Read fresh feedback before continuing. No sample has been lifted or imaged.

The subsequent shallower23 pointing trial retained the empty jaw location but
did not achieve horizontal pointing. Body-aligned previews26 likewise retained
large pointing errors and were not executed. In contrast, down-hover29 completed
the existing native jaw-preserving downward path, with maximum encoder/model
closing tilt0.656deg and final0.310deg, without a reported fault. Fresh stationary
snapshot1793985509500399713 confirms the open, downward hand above the flask;
public tool axis was[.010,-.702,-.712]. This establishes a usable empty approach
posture, not a grasp. Cap30 remeasures the visible pink cap with accepted side
and RealSense rays (1.060mm residual); manual correspondence remains a hypothesis.

Cap-hover31 reached the20mm-up cap hypothesis, maximum modeled jaw tilt0.445deg.
Top-descent32 then displaced and tilted the flask before closure, despite no
reported native load fault (maximum tilt0.582deg). A collision event was marked.
No close was attempted. Withdraw33 reversed upward50mm with the hand open;
fresh all-camera images show it empty and clear above the displaced flask,
which remains on the table. Maximum tilt0.175deg, final0.036deg. The cap30
target is now stale. Ray consistency and a modeled jaw target again did not
establish actual opposing pad placement. Do not repeat the approach or describe
it as a successful grasp. The operator subsequently explicitly instructed the
agent to separate the flasks itself and measure the stage using depth, the
existing reconstruction and permitted light stage-disc contact, avoiding the
objective. Do not ask for physical separation or stage measurements again.
Full-cycle commissioning remains incomplete and no imaging request has been issued.

The SAM-first microscope reconstruction `stage01/pipeline.json` ended partial.
It identifies the stage but cannot establish its aperture centre metrically:
the registered cameras see the plate edge-on and the opening is visible only
in unregistered head RGB. The reconstruction also flags lamp projection
disagreement and an unmodelled thin stem. It is not a qualified placement or
objective-clearance model. Fresh depth and physical exploration are authorized;
the automatic cycle still lacks a commissioned physical backend.

Continuation34–56 used the existing public adapters. Nudge36 rotated/displaced
the small flask and improved separation. Its encoder/model closing tilt peaked
at4.234degrees despite level planned knots, so it did not preserve ideal level
throughout contact. Close41 was empty. Body alignment44 achieved negative18.426
degrees of a requested19degree wrist roll, retaining its underreach verdict.
Body close48 initially stopped at64.1mm but lift49 closed empty and left the
flask on the table: body-edge resistance was not attachment. Both failed grasps
were marked. Use explicit tool-point waypoints when forwarding level_closing:
the legacy distance branch does not use it, and the native distance/point-down
branch rejects this combination before dispatch. Trials56/57 moved nothing;
58 used explicit displacement with0.285degree maximum encoder/model tilt.

Stage37's automatic selector chose the cream focus/base region; that candidate
was rejected before motion. Manual stage49/50 model-plane projections exposed
the grazing-view sensitivity: the earlier model plane was181.5mm above table,
while two fresh RealSense stage-edge depth samples in stage51 measured190.31
and190.57mm. These are surface samples, not verified disc-centre coordinates.
The existing measure_scene CLI now optionally calls its existing
reproject_robot_points function with --project-views, preserving rejected head
calibration and returning no head metric annotation. No new transform is fit.
Cap54 gives a fresh two-camera candidate about31mm above table; body55/56 uses
a30mm body-height hypothesis instead of the earlier15mm assumption. Current
receipts and images, rather than this chronological record, determine next action.

Body close61 was empty. Clear62/open63 recovered. Negative45degree roll65
achieved44.697degrees and made both pads visible; the preceding negative70degree
preview64 exceeded the existing wrist command range and dispatched nothing.
Descent66 tipped the small flask onto its narrow edge (event recorded), leaving
the cap/neck between visible opposing pads. Reviewed stationary cap close67
stopped at25mm/ratio0.3614. Lift68 raised the same whole flask50mm in fresh head
and side images, retaining0.3614; maximum encoder/model jaw tilt0.573degrees.
This is the first verified pickup in this run, by cap/neck rather than body.

Held-return69 used one native path and returned to the initially measured flange
point(.3057,.1137,.8957); measured endpoint(.3064,.1151,.8977), about2.54mm away.
Fresh images show the same flask still held, aperture0.3614. Maximum jaw tilt
0.637degrees, final0.232degrees. Actual pointing differed37degrees from desired
down while the level-closing objective remained satisfied. Total upper call
49.378s; nominal duration10s is not total time. The existing reviewed_vertical_move
now forwards lower move_path_and_capture's waypoint_targets to support this
measured absolute return, including current-run flange-vs-jaw reference settings.
No pose is an API default.96 adapter tests passed; full cycle is still incomplete.

Stage70's new tabletop plane fit was inconsistent and its preview was not
executed. Stage71/72 instead use an opaque stage depth point and the existing
level_with projection with runtime vertical, avoiding that table-plane fit.
The side reprojection agrees with stage-edge identity. Optical-axis-foot and
entry selections remain geometric hypotheses until actual placement/illumination
review; no microscope support or imaging completion has yet been established.

### Historical October28 commissioning state

Latest physical evidence is `move/level_jaw_api/body185_park/` and the
read-only three-camera reassessment `body186_reassessment/` (2026-10-28).
These supersede the earlier chronological descriptions below. The selected
foreground clear flask lies on the table, the microscope stage is empty, and
the empty arm is folded clear. Public park reported `reached=false`, maximum
residual0.0539rad, retaining the wrist angle. The lease was released; no imaging
request was issued. Head remains refused, while current side/RealSense physical
calibration checks pass. The source flask is fully visible only in head RGB.

The prior cap grasp and lift worked (body126, aperture37.1mm; body127/129 lift
images). Carrying did not preserve a usable placement attitude. Body154's
projected end-face overlap was wrongly judged to be stage support: opening
tilted the flask, and body156 withdrawal dropped it to the table. Microscope
displacement was observed in body143/145, so their earlier fixture targets are
obsolete. Body178/182 shoulder/body closes were empty0.7/0.8mm. A renewed attempt
needs actual opposing contact and a viable broad-face placement route, not a
repeat of those same ambiguous closures or the failed end-face release.

Read-only diagnosis found an additional planning error: `paired_reach` fitted
an explicit target normal but evaluated source-normal preservation. Its existing
API now reports both sampled source deviations and target errors. Preservation
mode retains the path criterion; an explicit changed normal evaluates the final
attitude against that target and reports intermediate deviations separately.
Neither endpoint attitude nor these synthetic tests establishes payload
clearance, attachment, support or centering. Caller-supplied normals remain
labelled hypotheses. The earlier body150 fit still failed independently on
38.35mm jaw error and50.19deg endpoint attitude error; this correction does not
turn it into an executable route. No real placement has validated this change.
Read-only `body187_attitude_audit` reused the archived source/jaw hypothesis
with the runtime model and the earlier fitted axis as optimizer seed. It still
failed:55.84mm jaw error and42.25deg attitude error. This is one local search,
not proof that all routes or grasps are unreachable. The physical arm remained
unchanged and unleased throughout. The related planner/composition tests passed64.

For the next applicable stationary close, reuse
`TopGrasp.close_with_evidence(observation=..., stationary_trial_reason=...,
capture_output=...)`, or its `close --observation ... --review ... --review-event`
CLI. It imports the existing close, multiview capture and event adapters,
retains negative contact verdicts, and does not infer a grasp from aperture.
The external-observation route is unit-tested but has no successful physical
grasp validation; it is not promoted. Resume event review without redispatching
the close. The release-support extension also failed physical validation.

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

The archived native-log audit (`contact/contact_seek/analyze_run.py --reports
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
2. Reuse `carry/bottle_to_front/measure_scene.py` for reviewed opaque
   stage/target landmarks. It retains raw images, measured depth, table planes,
   explicit hypotheses, and the exact source exposure. Transparent depth can be
   background. A stage-edge point is not automatically its centre.
3. Use `align-grasp-direction` and `reach-tool-angle` only when the observed grasp
   needs an orientation correction; equal finger heights are now requested. If roll stalls, inspect the actual receipt and
   use `move/empty_jaw_relief/plan.py --rank-level --angles-deg ...` to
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
6. Use `cap/cap_rotation/reviewed_vertical_move.py` to compose current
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

`microscope/microscope_imaging_cycle/test_imaging_handshake.py` tests the real
module against isolated temporary state/log files. It found and now covers a
bug where `done(sample='other')` completed the current request. The shared fix
keeps waiting for the matching sample; unnamed PC signals remain compatible.
Seven tests pass, including the older done-plus-mismatch state that an already
running service may still write. No service was restarted. No live imaging
request or physical cycle was run to test this
change, and no promotion is justified by these tests alone.

## Evidence and open work

Current run data is under `microscope/microscope_imaging_cycle/`. Stage-edge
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
values. `move/level_jaw_api/retreat01` executed an empty 80mm withdrawal:
377 measured joint samples gave maximum model-derived tilt0.854deg and final
0.298deg. Fresh three-camera images showed unchanged stage flask and empty tool.
This verifies one empty retreat, not a loaded transfer or complete cycle.
The isolated shared-source delta is `move/level_jaw_api/hub.patch`;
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

`calibrate/position_calibration/review_calibration_marks.py --audit-depth`
extends the existing native mark-review adapter with archived depth diagnostics,
importing the existing RGB-D overlay. Optional `--observation-directory` compares
a saved multiview observation. `--find-api-query QUERY` calls `hub.apis.search`
after review and writes both receipts to `combined_report.json` (directive133).
It never executes search suggestions. Run inputs remain explicit; no sensor
correction, acceptance threshold or robot pose is embedded. The offline test
`test_calibration_review.py` checks that distinct robot/depth motion is retained,
NaNs are handled in statistics, both reports are saved and source files unchanged.
Evidence is in `move/level_jaw_api/head_depth_*`,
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
passes. `microscope/microscope_imaging_cycle/reach_tool_hub_executor.patch`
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
