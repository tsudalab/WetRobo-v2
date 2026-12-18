---
name: empirical-image-calibration
description: Check calibration readiness as part of WetRobo manipulation tasks, including grasping and placing a flask, without requiring a separate calibration request. Reuse valid references and run the Python local image-motion calibration workflow when observed tool alignment requires it. Also use for explicit position-calibration and calibration-replay requests.
---

# Empirical image calibration

## Calibration authority (operator, 2026-10-16)

The camera transform (`registry/calibration/<camera>.json`) is written **only** by the
hub's own measured calibration: `calibration_status` to read it, `calibrate_camera` to
redo it (zero -> home -> eleven poses, rotation fixed by the table normal, accepted only
when the table-normal and base-face checks pass). If `calibration_status` says
registered and the checks pass, do not re-derive, refine or correct the transform —
not by this workflow, not by CAD or silhouette fitting. This workflow is a local
image-motion measurement for a task; it never writes or "corrects" the calibration.
On 2026-10-16 two sessions spent hours here while the real fault was a 12 degree
rotation in the record that only the physical checks exposed (knowledge policy #141).


Fit recognition to observed hardware motion. Keep the existing CAD as a planning
aid; do not require the real image to match it before measuring actual response.
This skill establishes a **local image-position correction**, not a global metric
camera transform, tool geometry certification, or successful object transfer.

## Automatic prerequisite for the requested robot task

When labowner requests a physical robot task (for example, "フラスコを下に置いて"),
include calibration readiness in the task without asking for a separate calibration
prompt or asking whether to use this workflow. Preserve the original manipulation
goal and continue it after any necessary calibration; completing calibration alone
does not complete a transfer request. A fresh session alone is not a reason to
recalibrate or move the arm.

Read the current workspace protocol and runtime robot/camera facts. Before a reach,
use fresh observations and the reuse triage below to decide whether the accepted
camera reference, tool geometry and any needed local image map apply. Reuse them
when verified. If camera registration is missing or refused, use the hub's supported
registration/validation route; this local map cannot replace an accepted transform.
If the task needs local tool/image correction, select the current tool from a fresh
image and run `calibrate/position_calibration/calibration_workflow.py` with measured
run inputs. Do not reconstruct its normal stages through repeated LLM calls.

Treat necessary empty-gripper calibration in an inspected free region as part of
the authorized manipulation task, subject to its existing constraints and the
normal own-lease/public-guard rules. If holding an object or lacking free space,
resolve that actual condition before attempting the empty-gripper procedure.
Review failures against fresh evidence, correct recoverable causes and use the
bounded resume path. Never blindly repeat an uncertain dispatched move. Ask the
operator only when a concrete unresolved condition needs their information or
physical intervention; report that condition and preserve the pending task.

For calibration embedded in another task, omit `--park-on-success`, retain the own
lease, verify the target again and continue the original task. Park/release when
the requested work is finished and the arm is idle. For an explicit standalone
calibration/replay request, verify and park as described below. Record actual wall
time separately from successful-phase sums; do not promise the previous 124-second
sum as a new session's end-to-end runtime.

## Deterministic workflow

After taking the normal own lease, capture a fresh baseline with
`empirical_motion.py capture`. Inspect that upright image once to select the
actual tool, visual jaw anchor and a free outward direction. Save the selection
as observation data. Then run the workspace entrypoint:

```bash
python calibrate/position_calibration/calibration_workflow.py \
  --hub-root HUB_ROOT --run NEW_RUN_DIRECTORY \
  --baseline FRESH_BASELINE_DIRECTORY --selection FRESH_SELECTION_JSON \
  --outward DX DY DZ --image-delta-norm DU DV --park-on-success
```

Use the destination's configured Python environment. `DX DY DZ` is an inspected
direction in that robot's frame; `DU DV` is an experimental image-goal offset as
fractions of the current image dimensions. These are run inputs, not coordinates
to copy to the next laboratory. The current collector's excursion sizes are
still experiment choices; inspect them against the available free region.

The entrypoint collects three independent responses and one held-out pose, fits
the map, checks the held-out error, executes one bounded image-goal probe, verifies
it with the frozen fit, saves the summary, and optionally parks. Each phase has a
log and elapsed time in `workflow.json`. A failed phase becomes `review_required`;
inspect its receipt and current hardware before deciding a correction. Re-running
the same run directory is refused unless `--resume` explicitly requests a reviewed
continuation of failed collection. Resume checks the saved selection, design,
last completed pose and fresh background before skipping completed observations.
An executed move without a completed observation requires separate recovery.
Parking on
failure is left to that review, since an obstruction changes the recovery route.

Each move exports its already settled frame and matching measured feedback
directly to the calibration observation. There is no second capture subprocess
or duplicate waiting cycle. The initial SAM mask and feature set are cached with
the baseline image hash; frozen-fit validation reuses them, rather than making
a new segmentation decision. Cached features are specific to this observation.
The current scene review and exception diagnosis still require judgment; routine
collection, fitting and verification do not require repeated model calls.

`workflow_timing.py --run RUN_DIRECTORY` separates successful-phase totals,
preflight, public motion calls, camera waits, parking and elapsed wall time.
The entrypoint writes this report automatically on successful completion.
Keep the Python runner responsible for normal phase transitions; use model
judgment only for initial scene selection and exceptions. Python orchestration
alone does not eliminate geometric false positives or shorten actuator calls.

### Second physical run, 2026-10-16

`empirical02` passed with rank three, withheld prediction error 0.172 px and an
actual image-goal error of 1.081 px. Its measured-feedback probe prediction error
was 1.920 px. All five post-motion capture gates ran online, taking 0.575–0.801 s
each (3.470 s total). Successful calibration phases summed to 123.835 s;
preflights took 24.429 s and public motion calls 83.062 s within that sum.
Baseline image to goal image took 909.881 s, including diagnosis and two reviewed
resumes. Parking separately took 105.095 s. Startup handover was not timed here.
This is a corrected continuation, **not an uninterrupted 124-second replay**.

The two rejected preflights classified attached wrist cable and metal bracket
points as external obstacles. `reviewed_self.py` applies an explicitly reviewed,
pose-bound SAM mask only while building geometric obstacle clouds. It checks
current feedback, fresh imagery and background agreement, intersects masks with
reviewed boxes, and reruns both geometric checks with their original margins.
The public motion adapter and torque/tracking/workspace/lease guards are unchanged.
The correction must be reviewed again after a pose/view change; do not reuse its
saved pixels elsewhere or broadly ignore all detections named cable. Automatic
classification of these exceptional self parts is not implemented. The next
speed improvement should address these exceptions and public motion overhead,
not shave more time from the already short image-confirmation gate.

## Reference and provenance

The metric coordinate system is the arm's robot frame, defined by its kinematic
model and joint reference. The empirical map pairs changes in encoder-derived
flange position with changes of a tracked real image anchor. It corrects local
image response; it does not independently measure true Cartesian travel or the
physical jaw centre. Pixel-goal success is not proof of millimetre accuracy.

The camera transform is the hub's measured calibration; read its provenance at
runtime before claiming metric accuracy.

## Choose the shortest applicable start

Do this read-only triage before acquiring a lease or commanding startup motion.
Zero/home is a separate handover operation, not evidence that camera calibration
or a saved image map must be recreated.

| Setup change | Reuse | Measure or verify now |
|---|---|---|
| Same robot, camera and tool arrangement | Accepted camera transform and local map within its observed region/orientation | Fresh anchor agreement, intrinsics, actual tool identity and applicability; a failed check needs diagnosis, not automatic full recalibration |
| Same robot and rigidly attached anchors, camera repositioned | Robot-to-anchor registration and unchanged tool geometry | Native tag-based camera registration, then independent tool/image verification; old image Jacobian needs remeasurement or separate validation |
| Entire robot/camera assembly moved with relative geometry preserved | Candidate camera transform and local map | Verify mounting/transport did not change them; measure the new support plane, gravity direction and obstacles |
| Table/fixture anchors moved relative to robot | Only verified unchanged references | Re-establish moved anchor coordinates through a valid reference; exclude their stale coordinates through the supported registry workflow |
| Different robot or changed tool mount | Procedure and software | Destination runtime geometry and reference registration, then the local response if needed; do not copy source robot coordinates |

A parked pose outside the sampled region means the local map is not applicable
there; it does not by itself invalidate the map. Recheck applicability when the
arm is in the intended working region. Changed laboratory background alone also
does not prove camera-to-robot movement. Use preserved rigid anchors or a fresh
matched tool observation instead of requiring the old room image to match.

For relocation, a rigid anchor fixture attached to the robot, with measured tag
sizes and a validated robot-to-fixture transform, can carry the reference between
labs. This is a proposed setup improvement, not installed hardware. The current
native camera registration needs at least three registered anchors in view and
passing image residual checks; it does not require arm movement. A different
robot still needs its own robot-to-fixture registration. Do not create a circular
reference by registering anchors from an unverified camera and then treating the
same anchors as an independent camera validation.

If a local map is needed, use the existing collector below: three independent
displacements, one held-out pose, and an image-goal probe. Select the work region
and tool orientation needed by the task first. Avoid fitting a region that the
task immediately leaves. Routine verified task motions may later supply new
response evidence, but that incremental update is not yet implemented here.

This triage is an operating procedure, not an implemented automatic cache gate.
Log separate elapsed times for handover, reference checks, response collection,
validation and retries. No shortened startup time or cross-lab success has yet
been measured. Do not advertise a seconds/minutes guarantee from frame counts.

## Fast start in a new place: collect only when needed

1. Read runtime robot facts, current notes, camera status and the arm state. Acquire
   your lease and let the hub perform its zero/home handover. Inspect fresh upright
   images; choose a free calibration region with an empty gripper.
2. Run `calibrate/position_calibration/empirical_motion.py capture` with explicit
   hub root, arm and camera. On this new observation select the actual gripper's
   point/box and an image anchor between its fingers. Save those normalized pixels
   as observation data. They are not reusable target coordinates.
3. Run `collect_empirical.py` with that baseline and an explicitly inspected
   `--outward` robot-frame direction. It derives vertical from the runtime profile,
   collects three linearly independent displacements and a fourth held-out pose,
   and preserves the baseline tool pointing direction. Its 60/50 mm excitation
   lengths are experimental choices: adapt them to available free space.

4. Run `empirical_motion.py track --affine --holdout-last` on the baseline and four
   samples. The SAM mask limits optical features to the real tool. Forward/backward
   flow, RANSAC and stationary-background registration check the measurements.
   Inspect the published tracks; a plausible matrix is not enough. The motion
   design must have rank three. Do not fit the fourth pose.
5. Use `probe_image_goal.py` for a bounded image-goal test in the sampled free
   region. It checks current measured joints and background, obtains a Cartesian
   displacement from the measured Jacobian, then invokes the normal public motion
   preflight. Evaluate a new observation with `track --fixed-fit` so the original
   map is frozen. Compare the tracked image anchor with the requested image goal.
6. Save results, actual images, limits and elapsed time. End an idle session with
   public `Arm.park()` on your lease, verify the result, then release the lease.

All paths above are relative to the workspace. Use each script's `--help` for
arguments. `move_capture.py` reuses the lab's public-API motion predictor and native
path checks. No candidate camera transform is installed by this workflow.

Observed first-run time from baseline image to image-goal result was 751 seconds,
including implementation and failed preflights. This is not a clean replay time.
The zero/home handover is separate. A replay should reuse the scripts and avoid
the earlier CAD-fitting exploration.

## What depends on this bench

### Level-jaw task integration (2026-11-07 experiments)

The existing workflow accepts `--level-config CURRENT_JSON` and passes it to
the existing collector and image-goal probe. Their `move_capture` branch calls
`move_reviewed.move_path_and_capture` with the native level-closing objective.
The configuration comes from the task's runtime arm capabilities. Collector
deltas remain flange displacements; a jaw target offset is removed from this
branch's level configuration. Pitch may vary, so this is not full orientation
preservation. No camera transform, tracker, IK or motor implementation is copied.

An experimental full-rotation branch's first2026-11-07 real probe stopped at
wrist torque5.066Nm and ended with21.878deg
orientation error. Do not use that trial as evidence of level-jaw preservation.
That branch was removed from the calibration CLI; the published extension
contains the tested level-closing mode only. Its failed trial remains archived.
The subsequent level-closing30mm collection completed with maximum measured
encoder/model tilt0.685deg, but its reviewed tracking had6.100px held-out error.
A15mm collection gave1.457px held-out error; the actual image-goal error was
2.038px, so the original2px workflow criterion remained failed. A later frozen
image refresh measured1.909px goal error and3.279px prediction error. These
are distinct observations, not a rewritten passing calibration. The existing
hover planner retains explicit coarse review allowances and original errors;
its optional execution imports the same move/capture adapter. None establishes
a physical grasp.

Evidence: `experiments/microscope_imaging_20261107/local-map01` through
`local-map03`, `hover-correction04_reference`, and `relevel01`. A new near-target
map is a new observation; do not reuse the higher hover map after leaving its
sampled region. A failed dispatched move must still be reviewed and recovered,
never resumed as if it had not moved. When feedback settles after a completed
sample, the collector now calls the existing capture API for a separate current
observation. It retains the original sample and does not repeat its motion.

Near-map11 validated this level mode and the reviewed resume on the real arm:
rank3, held-out0.766px, actual image goal1.968px, measured-feedback prediction
error1.284px,95 tool-feature inliers, background displacement maximum0.351px.
The original2px image-goal criterion passed. Wall time was250.860s including
the interrupted collection and diagnosis; baseline exposure to probe exposure
was296.293s. This is a resumed run, not a clean replay. The image-goal motion's
encoder/model jaw tilt maximum was0.496deg. No flask was transferred.

### Hardware and observation dependencies

The current collector uses the Piper public adapter and the lab's articulated
path auditor. The first run inspected robot +x as the free outward direction;
that direction must be selected again elsewhere. The printed tool label, finger
edges, visible background, lighting and camera view supplied usable features.
Camera rotation, arm vertical, tool axis and limits are runtime values.

The local map is invalidated by a changed camera, substantially different tool
orientation, unreliable feature identity, or movement outside its sampled region.
Apparent image scale mixes depth and rotation; do not interpret it as measured
absolute depth. A manually chosen image anchor is not a precise 3D jaw offset.

## Measured result and failure modes

### Post-motion capture timing

`empirical_motion.py capture`, `move_capture.py` and `park_arm.py` now use
`settling.wait_capture`. After final public hold, observe joint feedback within
0.0008 rad of the stability anchor for 0.5 seconds, resetting on drift. Accept a
camera publication newer than the stability confirmation only after at least
three distinct post-boundary publications and two different RGB hashes. Check
freshness and feedback again; time out rather than accepting an old frame.
The routine gate checks encoders and camera freshness; the pixel-drift criterion
below was measured offline and is not an online tool-tracking gate.

Four actual empty-gripper translations (forward, up, back and down) were each
recorded for 12 seconds on 2026-10-16. The first two informed a one-second
stability candidate, which selected frames online at 1.249 and 1.165 seconds on
the last two moves. Replaying 0.25/0.5/0.75/1/1.5/2-second windows on all four
recordings showed that the adopted 0.5-second window selected at
0.663–0.747 seconds; subsequent tool-feature displacement p95 remained at most
0.170 px against a late three-second reference (criterion 0.5 px), with unchanged
joint readback. The shorter 0.25-second window saved time on only one recording;
0.5 seconds spans approximately two of this camera's 0.251-second intervals.
These are policy comparisons on recorded physical moves, not four new online
trials of the shortened policy. See `settling01/summary.json` and the preserved
individual images, joint samples and selection reports.

The camera broker publishes host times after receiving images; sensor exposure
timestamps and end-to-end latency are unavailable. A later publication alone
does not prove exposure after the stop. Multiple changing frames plus measured
stability reduce this ambiguity without claiming an exposure-time guarantee.
All first available post-hold images already met the visual criterion, so these
trials did not locate the physical minimum settling time. About 0.7 seconds is
the measured confirmation cost in this setup, not a universal optimum.
Re-evaluate for another camera cadence, tool orientation or payload; liquid and
object motion are not established by stable robot joint angles.

To repeat the measurement, use a fresh inspected free region and run the normal
guarded `move_capture.py` with `--settle-record-s 12`. Select actual tool-only
feature boxes in the recorded final images and run `settling.py analyze`, then
`summarize_settling.py` over the trials. Never reuse the image boxes as coordinates
at another bench. The initial 40 mm trial was refused by the nominal path
predictor before dispatch; all four recorded translations passed both native and
articulated path checks. This measures settling, not target-position accuracy:
one downward move had 11.27 mm target residual under the public compensation.

The 2026-10-16 run had rank-three excitation. Its withheld-pose image prediction
error was 0.520 px. A subsequent image-defined real move reached its requested
image marker within 1.232 px, using 45 tool-feature inliers. The same move's
prediction from measured Cartesian feedback differed by 2.616 px; accuracy is
therefore not uniformly subpixel. Maximum background displacement was 0.225 px.
See `calibrate/position_calibration/empirical01/summary.json` and the source
reports under that directory. A 2 px image-goal tolerance was the experiment's
criterion, not a metric positioning guarantee. No flask was grasped or moved.

Similarity-only tracking failed when tool appearance rotated; full affine image
tracking retained coherent actual finger features. Chaining surviving features
through all endpoints lost too many; direct baseline-to-pose affine tracking
worked in this run. Preserve failed results instead of lowering the feature gate.

The named gripper detector selected the shoulder in earlier observations.
Re-label the real tool on a fresh image and inspect the resulting mask before
using it. A broad mask that includes equipment is not a valid self mask.

One path check refused the occupied start at 19.7 mm against a 20 mm margin, while
all later points moved farther away. A narrowly reviewed monotonic-retreat option
was prepared and unit-tested. The eventual execution had both normal native and
articulated checks pass; that exception was **not used**. Never turn it into a
general collision waiver or alter runtime torque, tracking, workspace or lease
guards.

## Replay scope

Submission was attempted as `empirical-image-calibration` and refused because no
task definition existed. Inspection found that the current scheduler judge checks
arm height, return distance, gripper aperture and torque; it does not independently
check image-goal error. No weaker task definition was installed merely to obtain
certification. Replay certification is pending an image-evidence judge; the live
measurements above are completed experimental results, not replay certification.

For a fresh-calibration replay, recompute selections and the image-motion map
from fresh observations. For routine operation, use the reuse triage above. Replay
success means a held-out image response plus an actual image-goal move, followed
by parking. It does not mean global camera calibration or microscope-flask
placement. Avoid grasping or approaching equipment merely to certify this task.
