# Continue the supplied-endpoint Molmo2-ER method

Operator decision, 2026-10-10: carry forward the earlier image-space route that
passed through the supplied target. SpatialLM remains deferred. MolmoAct2-DROID
joint actions and unverified Franka-to-Piper Cartesian normalization are not the
execution interface of this experiment.

Latest checkpoint, 2026-10-12: Run12 achieved 58.527 degrees of reverse wrist roll
and a public pointing adjustment (estimated planar closing error 0.839 degrees
before the next descent). Run13 widened to 55.5 mm at a measured clear hover,
relocalized, and partially descended. Native tracking then stopped: the final
segment commanded joint4 by 29.34 mrad with no measured response. Geometry and
contact-load checks passed; no close or pickup followed. The flask shifted
19.73 mm on the saved height plane, beyond the 10 mm threshold; new target and a
lift-first recovery intent are saved in `run13_aligned_grasp/new_target_intent.json`.
That intent is not executable until controller response, fresh target orientation
and the complete new path are checked. Current arm is stationary with open jaws;
do not replay the old target or assert the original alignment still holds after
contact. Actual sequence: `run12_reverse_range/alignment_sequence.json`.

Earlier checkpoint: **run08 also closed empty**. Its reviewed descent
left a 10.538 mm jaw-goal error and an occluded cap without a load fault. After a
fixed-orientation IK refusal, a checked retreat with a small pointing adjustment
moved the jaw 48.366 mm upward and 1.887 mm laterally; reopening then reached
0.4929. A better auxiliary-camera view of the cap and inner pads is the next
step, followed by a fresh target observation. No further blind attempt is planned.
The method has not completed a pickup or certified replay, and these failures do
not establish a calibration fault. Read newer execution reports before resuming.

## Preserved method

1. Measure the actual jaw from runtime robot geometry and identify the named cap
   in fresh images. Supply their image coordinates as start and target anchors.
2. Ask pinned Molmo2-ER for an ordered image-space candidate. Preserve its exact
   generated text, image hash, prompt and coordinate transforms. No intermediate
   points are supplied. The unmodified condition rejects points missing the
   target; endpoint replacement is a separately named, explicit adapter condition
   described under Run02, never a correction attributed to the model.
3. Convert model pixels through the accepted camera calibration and measured
   table plane. Explicit adapter heights are separate from model predictions:
   current measured jaw height, a stated grasp-height hypothesis, and 50 mm hover.
   The product-height hypothesis is not a depth measurement through the flask.
4. Check current target displacement and public Cartesian pose feasibility.
   Use actual opening and mount geometry, then the hub path check plus a rotating
   tool sweep. Authorized table/flask contact does not remove other obstacles or
   live load/tracking guards. Geometric refusals require linked predicted video.
5. Approach through `Arm.move_to`, inspect the fresh pregrasp image, and only then
   consider closure. A model sketch, passing IK, or a partial gripper opening is
   not evidence that the flask was grasped.

## Files

- `prepare.py`: fresh images, named SAM cap, projected measured jaw, provenance.
- `../molmo2_er_offline/infer_fresh_route.py`: original assumed-coordinate prompt
  with S/T labels; separate prompt adaptations retain their own manifests.
- `lift_route.py`: offline coordinate transformation and explicit height lifting.
- `anchored_adapter.py`: separately opted-in measured endpoints, with optional
  target-aligned hover H; retains the original rejected model route and deltas.
- `render_route.py`: original route and metric reprojection, separately labelled.
- `validate_pose.py`: public-API pose prediction and nominal rotating tool sweep.
- `execute_route.py`: single approach step, dry run by default; stops before
  closure. Requires a candidate, unchanged calibration, current target and pose.
- `assess_pregrasp.py`: two fresh cap observations, jaw/gap/closing-axis metrics
  and published tool overlay; optional `--candidate ... --step ...` distinguishes
  the intended jaw goal from cap center. Advisory only, with no motion or closure.
- `endpoint_probe.py`: public-API endpoint feasibility, mounted finger/table
  geometry, cap fit and explicit jaw-offset/orientation search; optional saved-ray
  height envelope and broader direction grid, with no motion.
- `audit_endpoint_visibility.py` / `summarize_endpoint_tradeoffs.py`: offline
  tool-triangle occlusion of saved cap masks and explicit threshold tradeoffs.
- `capture_views.py`: stationary sequential side/overhead RGB evidence, timestamps
  and measured joint drift; overhead is qualitative when its calibration is refused.
- `audit_calibration_depth.py`: same-frame closed/open model depth comparison
  and archived-pose comparison; no registration changes.
- `finish_grasp.py`: reviewed fresh-image closure and guarded vertical retreat;
  optional retreat `--axis` recomputes the flange offset for a true-up jaw goal;
  requires separate visual object-lift evidence before claiming a grasp.
- `probe_retreat.py`: bounded read-only public-API pointing search around the
  current measured axis, preserving a measured jaw plus true-up retreat goal.
- `reviewed_mask.py`: explicit stationary semantic-mask review bound to source
  hashes, current pose, age and prompts; default unreviewed SAM stays strict.
- `diagnose_segment_start.py`: saved-log segment-start diagnosis and unapplied
  hub/kit patch proposals, without hardware calls.
- `compare_saved_cap.py`: two archived runs on the same saved plane/calibration,
  plus archived pregrasp geometry against both targets; no capture or motion.
- `diagnose_refusal.py`: exact saved blocker projection and support-plane
  comparison. An explicit archived-target fallback is historical, not current.
- `audit_negative_point.py`: saved RGB with positive-only versus positive/negative
  SAM prompts; immutable masks, centroids and source hashes.
- `audit_saved_transform.py`: saved transform, axial jaw-offset consistency and
  height-to-position sensitivity; no calibration changes.
- `audit_cap_depth.py`: native depth-pixel distributions, interior erosions and
  elevated components; no capture or color-based mask extraction.
- `table_point_support/`: optional public support-selection patch and tests;
  applied by the coordinating agent after review.
- `violamo_reference.json` / `.pdf`: manufacturer nominal dimensions, separate
  from live target height or pose measurement.

The earlier successful 2D control is
`../molmo2_er_offline/assumed_route_cases.json`, case
`target_after_withdrawal__coordinates_assumed`, with original results under
`../molmo2_er_offline/results-assumed/`. It is an image-space example, not a
validated 3D grasp. Its old pixels must never be replayed on the current bench.

## Initial run01 observation

`run01` was captured after the hub's lease acquisition automatically reset the
arm through zero to home. That initialization was real motion, independent of ER.
Raw RGB, depth, exact cap masks, runtime profile, calibration and two fresh target
observations are saved together. Marked/cropped inputs are variants of this same
observation, not later observations. Consult each run's results for success or
abstention; this document does not claim a completed hardware grasp.

The converter's reprojection error measures algebraic consistency, not camera
accuracy. An illustrative model lift can have lateral travel after 3D conversion;
its vertical and horizontal components are reported separately and require review.

## Measured preparation, 2026-10-11

`stage_hover.py` successfully moved through the public Cartesian API to a point
100 mm above the freshly measured cap-height target, with a reachable oblique
tool direction selected by `search_hover.py`. This was deterministic preparation
for a new ER observation, not execution of an ER route. Record:
`run01/prepare-hover-1791644715307629401/report.json`.

The achieved jaw was 2.76 mm from the preparation goal; axis error was 0.8 degrees.
No load guard fault occurred. The table-ray target proxy changed 0.62 mm relative
to the original pair mean, within observed repeatability. The API's stricter
1.5 mm flange flag was false (1.78 mm measured); the separate 8 mm preparation
tolerance was met. This does not establish grasp accuracy or successful closure.
`run02` is the fresh post-motion observation; run01 routes cannot be dispatched
from this changed starting state.

`validate_pose.py` now checks the same complete articulated samples in batches
using four CPU workers. All 751 saved minimum distances and nearest points were
bitwise identical after the optimization; replay took 17.87 seconds. See
`run01/sweep_optimized_validation.json`.

## Run01 findings, 2026-10-11

The supplied-endpoint ER method above remains the selected approach. Its transfer
to the current home-pose observation has not produced a model route: all seven
current-image conditions returned `insufficient_visibility` with empty waypoints.

| Condition | Job | Result |
| --- | --- | --- |
| Original hypothetical prompt with S/T, raw image | 41751 | Abstained |
| Same prompt, full upright image with S/T rings | 41757 | Abstained |
| Same prompt, unmarked endpoint crop with remapped coordinates | 41757 | Abstained |
| Image-space candidate; external metric validation explicitly separate | 41761 | Abstained |
| Direct image-annotation fallback | 41761 | Abstained |
| Exact original A/B prompt on current raw image | 41762 | Abstained |
| Exact original A/B prompt, recorded cap SAM cyan mask and box in the older visual format | 41763 | Abstained; generated text byte-identical to the unannotated current A/B condition |
| Exact original A/B prompt on the archived successful image | 41762 | Proposed five points; generated text byte-identical to job 41739 |

The old positive control confirms that the previous result remains reproducible.
The current A/B condition shows S/T renaming alone does not explain abstention.
Image content and endpoint geometry both differ between current and old inputs,
so their individual effects are unresolved. Job 41762 also records nonempty image
tensors and image tokens supplied to generation, ruling out an omitted image
argument in that check. The earlier job 41760 failed before model generation due
to a missing parser helper and is excluded from the seven model outcomes.

The SAM-format control uses the recorded `frame_1.npz` cap mask, the original
bounding box, `.65*RGB + .35*cyan`, a three-pixel cyan outline, and the original
default-JPEG-to-upright-PNG pipeline. No S/T markers or intermediate points were
added. Matching that visual format did not resolve abstention on run01. This
remains the saved pre-staging observation, never a new post-movement target.

Preserve every original answer. The old route remains an archived control and
must not be copied onto the current image or substituted for an absent current
route. These seven conditions share one observation and are not seven physical trials.
All listed inference jobs have ended; no GPU remains allocated by this sequence.

`current_route_summary.json` contains result hashes, full reasons and input
provenance. Rebuild it with `python experiments/molmo_er_grasp/summarize_current_routes.py`.
Marked/cropped transforms remain in their respective manifests. A new observation
after a separately validated staging move must receive a new run identifier.

## Run02: executed approach, no completed grasp

After measured preparation, the new raw-image and SAM-annotated A/B conditions
each produced six model points. Their proposed grasp pixels missed the measured
cap anchor by **52.13 px** and **52.24 px**, respectively. The unmodified converter
still rejects these routes because the grasp pixel lies outside the saved exact
SAM cap mask. Inference is recorded under `run02_ab_pair/results/`; the rejected
original is also retained inside each anchored candidate.

The separately opted-in `anchored_adapter.py` condition keeps the **three ER
intermediate approach pixels**, projected onto explicit adapter height planes.
It substitutes the measured current jaw for start, the fresh SAM target ray
intersecting the declared height plane for grasp, and **grasp + 50 mm along the
runtime true vertical** for lift. These endpoints are deterministic constraints,
not ER predictions. The final ER intermediate was about 52 mm laterally from
the measured target; `--append-measured-hover-anchor` adds **H**, 50 mm directly
above that target, before descent. H has no corresponding model waypoint.
The original model points, substituted endpoint distances and point sources are
preserved in `run02_ab_pair/raw_anchored_hover_candidate.json`.

The [model/adapter comparison](http://100.64.0.1:8090/analysis/labowner/20261010-151608-er-grasp-route-56a414ba.jpg)
separates those sources. Neither a planned lift arrow nor the diagram proves a
grasp or an executed lift.

Actual public-API execution at this checkpoint:

| Execution step | Source | Recorded endpoint | Result |
| --- | --- | --- | --- |
| 1 | ER intermediate pixel + adapter height | Jaw error 3.01 mm | Moved; fresh target retained |
| 2 | ER intermediate pixel + adapter height | Jaw error 2.76 mm | Moved; fresh target retained |
| 3 | ER intermediate pixel + adapter height | Jaw error 3.18 mm | Moved; fresh target retained |
| 4 / H | Added measured-target hover | Flange residual 1.32 mm | Moved; subsequent named-cap detection failed |
| 5 / descent | Measured grasp endpoint | No achieved endpoint | Not dispatched |

For steps 1–3, flange residuals were 2.11, 1.79 and 2.38 mm: the API's 1.5 mm
flag was false, although the separate approach jaw tolerance was met. Target
proxy changes were 0.84, 0.17 and 0.66 mm. No recorded load-guard fault occurred
in steps 1–4. H's post-motion detection failure means its target verification
did not complete; it must not be called a fully verified pregrasp. Records and
the saved-image checkpoint animation are under `run02/execution_checkpoints/`;
that animation is a sequence of recorded checkpoints, not continuous motion video.

The descent dry run `step-5-1791645819095862604` passed numerical pose and geometry
checks. The subsequent attempt `step-5-1791645834234668165` used a new depth frame
and was refused before dispatch: **9.3 mm** tool clearance versus **20 mm** margin,
with the explicit table/target contact policy already enabled. See its
[predicted refusal video](http://100.64.0.1:8090/analysis/labowner/20261011-002401-path-refused-19c5f05a.mp4)
and [exact evidence](http://100.64.0.1:8090/analysis/labowner/20261011-002401-path-refused-19c5f05a.json).
This is a geometric prediction, not physical contact or a physics simulation.
The earlier pass does not supersede the refusal from the later frame.

At the end of run02, the executor reported an all-black
side RGB image (`look` 00:25:25 and a subsequent broker image), despite fresh
timestamps and valid depth. The arm was left at H; **no descent, closure or grasp
had been completed**. This historical checkpoint was superseded by the fresh
initialization below. Timestamp freshness and depth validity alone do not establish useful
visual evidence. Do not reuse old target pixels after movement or a visibility
failure. This section records that checkpoint, not an automatically updated state.

A reusable experimental workflow draft is in
[skills/molmo-er-route/SKILL.md](../../skills/molmo-er-route/SKILL.md). It is not replay-certified.

## Run04, 2026-10-12: approach executed, closure empty

Visible live RGB was restored and `go_zero()` completed zero then home, recorded
in `resume_20261012/report.json`. The accepted camera registration was read at
runtime. A separate deterministic 100 mm staging hover then executed through the
public API (`run03/prepare-hover-1791761491305336569/report.json`): jaw error
3.82 mm, axis error 0.9 degrees, target-proxy shift 1.01 mm, no load fault. Its
2.10 mm flange residual exceeded the API's 1.5 mm flag but met the stated staging
tolerance. Run04 is the new observation after that motion, not a replay of run02.

The calibration depth audit did **not** establish a 41–44 mm camera displacement.
On one frozen home frame the median residual changed from 35.56 mm with closed
geometry to 32.65 mm with measured opening: opening explains only 2.91 mm. The
older home frame under the same transform had 38.92/37.93 mm residuals. The
current gripper mask includes wrist/arm, invalidating centroid-based drift claims;
the projected silhouette roughly overlaps the visible hand. Remaining depth,
occlusion, geometry and along-ray calibration effects are unresolved. The audit
supported conditional use of the accepted registration for a guarded staging
hover, not millimetre grasp accuracy. No calibration or acceptance threshold was
changed. See `calibration-audit-20261012-home/interpretation.json` and the
[same-frame comparison](http://100.64.0.1:8090/analysis/labowner/calibration-depth-audit-1791761243922237486.png).

Job 42048 used fresh run04 A/B anchors. The **raw-image model grasp matches supplied
B exactly: 0 px** in its normalized output; start is 1.92 px from A. The paired
SAM-annotated condition misses B by 77.65 px and remains rejected. These are
image-space errors, not grasp accuracy. Unlike run02's 52 px miss, the raw run04
unmodified converter accepts its target pixel, while physical feasibility remains
external. See `run04_ab_pair/endpoint_audit.json` and the
[raw baseline comparison](http://100.64.0.1:8090/analysis/labowner/20261011-233937-er-grasp-route-5764ea6c.jpg).

`run04/endpoint_clearance_probe.json` identified a separate physical problem:
descending with the current pointing direction predicts the lowest finger
8.65 mm below the table and a 14.93-degree closing-axis tilt. A bounded public-API
pose search selected a different pointing direction and a jaw goal **6 mm above
the fixed paired cap-center estimate along true up**. It does not reproject the
cap ray at a fictitious new cap height. Predicted closing-axis tilt is 2.06 degrees
and lowest-finger height is +2.49 mm; cap closing-axis offsets are 0.39/0.47 mm
and axial offsets 4.98/5.34 mm. These depend on the height prior, mounted CAD and
an inferred pad-span proxy; they are not measured contact or proof of grasp.

`run04_ab_pair/raw_physical_endpoint_candidate.json` explicitly records this
orientation and offset, preserves the three ER approach pixels and their height
planes, and adjusts grasp, added H and true-vertical lift consistently. Mean-target
averaging and the physical jaw offset are adapter choices, separate from the
model's exact B. The comparison is saved alongside the candidate as
`raw_physical_endpoint_comparison.jpg`.

The first step partially moved through three internal segments, then stopped
before another segment with `Joint segment exceeds 0.15 rad`; there was no recorded
load/tracking fault. Saved logs support a settling race: a target clipped to
0.14 rad before waiting can exceed the unchanged 0.15 rad guard after the measured
start settles. The offending start/target pair was not logged; the approximately
0.1546 rad reconstruction is an inference. `run04/segment-start-audit/` contains
the evidence and checked, **unapplied** patch proposals to clip from the settled
start and record preflight data. Shared hub/kit guards were not modified.

After fresh revalidation, the same public Cartesian step completed on retry:
**jaw error 1.699 mm, axis error 0.5 degrees, flange residual 0.89 mm, no load
fault** (`run04/step-1-1791762259331455876/report.json`). Named-cap detection failed
afterward, so that report ends with a target-detection error despite the completed
move. The operator-facing fresh image was reviewed as showing the cap unchanged;
this is not a successful automated post-motion target measurement. Subsequent
approach and descent reached a pregrasp pose. The cap was occluded in the two
`run04/pregrasp01/` observations, leaving automatic cap-fit assessment unknown.

Before any close, `assess_pregrasp.py --candidate ... --step ...` reports actual
jaw error to the intended offset goal separately from error to cap center, paired
target jitter, mounted closing-axis gap and inferred axial pad span. Its older
cap-center advisory can be false for an intentional offset; that alone is not a
close dispatch rule. Transparent-target height remains an explicit usable prior,
not an invented depth measurement. `finish_grasp.py` checks the reviewed image's
capture timestamp and current arm state, rejects black RGB, compares closure to
the runtime empty baseline, and checks a guarded lift. Opening above baseline is
only a holding candidate; visible object motion is still required for success.
Neither these helper checks nor the route diagram constitute a completed grasp.

The reviewed run04 closure was **empty**: measured ratio 0.0014286 versus runtime
empty baseline 0.0014, with no holding candidate and no load fault
(`run04/close-1791762941236556960/report.json`). The visible pink portion stayed
beside the closed fingers; opposing pad surfaces and the full cap were occluded.
The [saved close comparison](http://100.64.0.1:8090/analysis/labowner/20261011-235734-empty-close-e049b7f3.jpg)
supports a lateral miss but cannot establish a metric correction from that view.
A guarded retreat then raised the jaw **49.356 mm**, with 0.436 mm lateral drift
and no load fault (`run04/retreat-1791762958177897392/report.json`). This was an
empty-hand retreat, not an object lift. Reopening afterward reached ratio 0.4929
(`run04/reopen-1791763050049819008/report.json`).

## Run05: moved flask, support-plane correction and completed retreat

Named detection failed after reopening. `run05_point` instead records two fresh
point-prompted SAM observations of the fully visible cap. Comparing their masks
to run04 through the **same run04 plane, calibration and height hypothesis** gives
**5.738 px / 7.412 mm displacement**, predominantly lateral. Pair scatter was
1.608 mm before and 1.651 mm after. Retrospectively, the new cap position lies
6.137/4.674 mm from the old pregrasp closing center, against a 5.95 mm nominal
half-gap budget; paired-scatter fit fails. The old cap position fit that gap.
This supports target displacement as a contributor, without identifying whether
descent, closure or retreat moved it or excluding calibration/model error. See
`run05_point/displacement_audit/` and the
[visible-cap comparison](http://100.64.0.1:8090/analysis/labowner/20261012-000346-saved-diagnostic-5759d75c.png).

`run05_point/recovery_candidate.json` is an explicit fresh-target recovery,
**not new ER output**. It uses the new observation's measured target/plane and a
cap-centered jaw goal instead of run04's +6 mm offset; the same-plane 7.412 mm
audit above isolates displacement rather than equating the two fitted targets.
The approach moved with 3.815 mm jaw error. The subsequent descent completed at
**1.967 mm jaw error, 1.01 mm flange residual and 0.5-degree axis error**, without
a load fault (`step-2-1791763320646053285/report.json`). Named verification then
failed. Review of its fresh image showed the flask had moved away from the
fingers; endpoint accuracy to the previous goal is not target capture.
**No run05 close was commanded.**

The attempted vertical retreat was refused **before dispatch**, at **18.322 mm**
versus the unchanged 20 mm margin, with the minimum at the starting pose. The
[predicted refusal video](http://100.64.0.1:8090/analysis/labowner/20261012-090348-path-refused-83b44948.mp4)
is geometric prediction, not contact or robot motion. Exact saved-frame diagnosis
projects the blocker onto tan table immediately beside the fingers, not the pink
cap or black gripper. The selected support plane had only 3.9% depth support;
the blocker lies −11.421 mm from it, so it survived the existing ±6 mm support
exclusion. The same frame contains another near-parallel bench plane: the blocker
is only −1.761 mm from that plane, and −0.167 mm from the saved bench plane.
See `run05_point/retreat-1791763423438994997/blocker_diagnostic/`.

All 12 saved checker distances replay exactly. Removing the alternate bench's
existing 6 mm band from the retained cloud raises the counterfactual minimum to
160.11 mm, but cannot restore points removed by the original exclusions. This
isolates a likely support-plane selection problem; it is **not a complete new
path approval**. The diagnostic's yellow target is explicitly an archived
reference, 234 seconds old, not the moved cap's current location. That refusal
was subsequently resolved as follows; it is not the latest robot state.

The coordinating agent applied the optional public `table_point` support-plane
selection patch, preserving the existing 6 mm support band and 20 mm margin.
A fresh table point selected the bench plane from the check's own frame, and
the revalidated retreat completed: **50.4167 mm upward, 1.9837 mm lateral**, no
load fault (`run05_point/retreat-1791763933678024410/report.json`). Only after this
lift did the gripper open fully; settled measured ratio was **0.9914**
(`run05_point/widen_settled.log`). No flask pickup was established.

## Run06: cap-mask semantics corrected on saved images

`run06_wide` was captured after that retreat and opening. The saved comparison
through the run05 plane/calibration/height reports **72.082 px / 94.855 mm**
cap-mask centroid relocation. The large movement and changed flask orientation
are visible; the precise center is less certain. New masks contain 564 and 483
pixels, and one includes more neck/clear region below the pink cap. The paired
scatter is 5.330 mm under the fixed old plane (5.218 mm in the new observation's
own mapping), so this must not be called measured physical jitter. See
`run06_wide/displacement_audit/visual_assessment.json` and its raw cap crops.

No run06 approach executed. On those exact two stored images, a reviewed negative
SAM point on the neck removed the inconsistent extension while retaining the
visible cap body. Areas 564/483 pixels became 448/464 pixels, and paired separation
under the saved new-plane geometry fell from **5.263 mm to 1.054 mm**. These are
differences between mask conditions, not physical movement or an absolute accuracy
bound. See `run06_wide/negative_prompt_audit/` and the
[same-image SAM comparison](http://100.64.0.1:8090/analysis/labowner/20261012-001754-saved-diagnostic-b0096c33.png).

`prepare.py`, `assess_pregrasp.py` and `execute_route.py` now accept optional
`--target-negative-point U V` with a fresh `--target-point U V`. The shared
`fresh_point_hit` helper sends SAM labels `[1, 0]`; omission preserves positive-only
prompting. Inputs must be finite raw-image fractions and the two points distinct.
Prompts are valid only for the reviewed stationary invocation; they are not
automatically reused after motion. No color heuristic or manual mask edit was added.

Optional `--table-point U V` is forwarded by preparation, execution and retreat.
It selects measured support from a freshly reviewed bare bench point, preserving
the ±6 mm support band, 20 mm margin and live guards. Missing public Hub capability
fails explicitly. `check_path` validates capture freshness once and reuses that
frame for both clouds, avoiding false staleness caused only by SAM processing.
Six support-specific tests passed. Prompt/assessment, task-pose and resume suites
passed 23 tests after negative-point support was added.

## Run07: wide-opening approach executed, closure still empty

`run07_cap/observation.json` records a fresh cap-only positive/negative-prompt
observation with **0.720 mm** paired separation and explicit bench selection.
Its recovery path is deterministic fresh-target adaptation, **not new ER output**.
Hover reached **3.158 mm** jaw error and descent **2.771 mm**, with no recorded
load fault. Named verification failed after motion; both `pregrasp01` images hide
the cap behind the front finger. Current cap-to-pad alignment remained unknown.
These errors compare FK jaw to the earlier assumed-height target, not a new
image measurement of jaw-to-cap distance.

The reviewed closure reached **0.0014286**, matching the runtime empty baseline:
**EMPTY**, not a holding candidate. Saved images show pink cap beside the closed
fingers but cannot establish a metric correction or when the flask moved.
Empty-hand retreat then rose **49.285 mm** without a load fault, followed by
reopening and later full widening. These were recovery operations, not flask
lifting. Records: `run07_cap/close-1791764541749774687/`,
`retreat-1791764575891683010/`, `reopen-1791764631367628453/`,
`widen-1791764980163399087/`, `execution_checkpoints/` and `close_diagnostic/`.

Saved actual pregrasp geometry predicts the lowest wide-open finger **4.039 mm
below** the saved support plane at **5.473° closing-axis tilt**; closed geometry
predicts only **0.689 mm below**. Widening at a tilted orientation increases the
low-side drop. This is a CAD/plane prediction, not proof of physical penetration
or the sole cause of the miss. Allowed table contact and no load trip do not
establish that a light flask cannot be pushed. See
`run07_cap/close_diagnostic/visual_assessment.json`.

The transform/jaw audit found no affine or offset-convention error. Registered
and saved transforms match; rotation is rigid to rounding. Replacing transpose
with inverse changes the lifted target by **0.000016 mm** and jaw reprojection
by **0.000391 px**. Requested flange plus runtime axial jaw offset reconstructs
the intended jaw exactly. This is algebraic consistency, **not calibration or
grasp accuracy** (`run07_cap/transform_height_audit.json`).

Height remains materially uncertain: at this saved view, **1 mm of assumed
cap-height change moves the inferred target 2.207 mm laterally**, including
2.079 mm along the measured closing direction. A hypothetical 5 mm height error
therefore means about 11 mm lateral change; this is sensitivity, not a measured
error or proposed correction. All 30/34 native cap depth pixels lie within
**−0.484 to +0.505 mm** of the bench. Central/eroded masks, neck and neighbors
contain no 10–40 mm elevated returns; the median hid no usable cap depth.
These frames **cannot measure cap height**. Do not replace the hypothesis with
zero from bench returns. See `run07_cap/depth_audit/` and the
[depth comparison](http://100.64.0.1:8090/analysis/labowner/20261012-002846-saved-diagnostic-3befbaea.png).
Two synthetic tests check minority elevated-return detection and native-pixel
backprojection with invalid-depth exclusion.

The [manufacturer drawing](https://aimg.as-1.co.jp/c/2/8589/04/02858901draw.pdf),
archived in `violamo_reference.pdf` and summarized in `violamo_reference.json`,
labels nominal **23.1 mm cap diameter** and **25.9 mm body thickness**. It explicitly
does not guarantee dimensions. Neither measures current cap-center height or
pose; the 15 mm height remains a separate hypothesis.

## Run08: reviewed descent and empty closure, retreat recovered

After recovery and full widening, `run08_level` records a new observation.
`robust_endpoint_probe.json` evaluates more level closing directions, explicit
upward jaw offsets and a declared 10–20 mm cap-height envelope at the actual
opening. Every height is intersected with each saved image ray and the same
support/calibration: changing height also changes lateral position. The nominal
15 mm target is retained; the explicit jaw offset does not relabel cap height.
Manufacturer cap diameter 23.1 mm and body thickness 25.9 mm do not measure this
live cap-center height. Axial pad span remains an inferred center-span proxy.

The bounded near-down search recorded 82 pose entries including baseline and
hover checks; five distinct grasp poses passed the requested numerical filters.
Pure-down candidate 65 with a +6 mm jaw offset predicts closing-axis tilt
0.00010°, minimum finger/full-tool height +5.620 mm and housing +78.395 mm.
Its cap-envelope lateral surface margin is 10.827 mm and axial-center margin
4.316 mm. These are conditional CAD predictions, not measured pad contact.
`endpoint_visibility/report.json` predicts **21.75–30.85% of the saved side cap
mask remains uncovered**, across paired frames and height hypotheses. Partial
visibility is not total blindness, and uncovered pixels do not prove inner-pad
visibility. The audit covers the tool triangles, not the entire arm.

The separate broad search tested 40 pointing directions at three jaw offsets
(124 entries including baselines), with no pose meeting all requested filters.
This is a bounded search outcome, not proof that a side approach is impossible.
Broad candidate 30 exposes the cap in this model but lowers a finger 14.57 mm
below support at 41.34° closing tilt. Relaxing only the preferred 2° level filter
still produces no broad candidate with 2 mm finger clearance; accepting merely
nonnegative finger height yields one with only 0.594 mm clearance and no predicted
side cap visibility. Near-down candidate 62, however, gives 29.90–40.07% predicted
cap visibility at 3.20° tilt and +2.986 mm finger clearance. Thus 2° is a preference,
not an absolute feasibility law. See `broad_endpoint_visibility/` and
`endpoint_tradeoffs.json`. Eight pure geometry/projection tests passed.

The explicit recovery adapter then moved from the retreat pose to the reviewed
50 mm hover through the public API. Actual jaw error was **3.621 mm**, tool-axis
error **1.3°**, and the load guard reported no fault. The report also records a
post-move target-finder failure; that does not undo the completed motion:
`step-1-1791765509118342692/report.json`. Stationary side and overhead RGB were
saved in `hover_views/` by `capture_views.py`; these are sequential frames, not
hardware-synchronized. The refused overhead metric calibration is not used for
placement, but its RGB can support qualitative occlusion review.

The first descent attempt stopped on uncertain fresh cap segmentation,
**before dispatch**, in `step-2-1791765599118813614/report.json`. A reviewed cap
contour subsequently enabled an explicit opt-in condition. Its NPZ/PNG hashes,
arm/camera, prompts, source frame age (at most 900 seconds) and unchanged pose
(at most 1.5 mrad) are checked. Each fresh mask must retain IoU at least 0.85 and
center shift at most 2 px. The finite SAM score remains advisory under this
semantic-review condition; the default unreviewed 0.85 threshold is unchanged.
The review is passed only before motion, with the age/pose/hash checks repeated
before dispatch. Paired localization, displacement, calibration, public pose/path
checks and load guards remain in force. The source review and later decision
are preserved; no subthreshold score is described as passing the original rule.

`step-2-1791766182302945308/report.json` records actual descent after fresh scores
0.80392/0.82434, IoU 0.87083/0.87619 and centroid changes 0.910/1.354 px. The actual
jaw remained above its intended goal, with **10.538 mm endpoint error**; achieved
closing-axis tilt was **0.1529°**. No load fault occurred, but the cap was occluded
and the post-motion named finder failed. These observations do not establish
opposing-pad contact. The separately reviewed closure in
`close-1791766301417098024/report.json` was **EMPTY**, opening 0.0014286 versus
the 0.0014 empty baseline. No successful grasp or object lift occurred.

The fixed-orientation retreat in `retreat-1791766328883156699/report.json` was
rejected **before motion by IK**, not by collision or load: axis residual 2.167°
at the joint-5 limit, despite a 0.915 mm position residual. `probe_retreat.py`
found strict-valid public Cartesian alternatives less than 5° from the current
axis, using the same measured jaw plus 50 mm true-up goal and recomputed axial
flange offset. The selected 4° alternative then passed fresh checks through
`finish_grasp.py --axis`. `retreat-1791766459574590587/report.json` records actual
**48.366 mm upward / 1.887 mm lateral** retreat without a load fault. Reopening
followed only after retreat, reaching 0.4929 in
`reopen-1791766523420724675/report.json`. Two retreat-goal tests and 28 reviewed-mask,
assessment, pose-acceptance and resume tests passed; they do not certify a grasp.
The coordinating run also passed all 71 experiment unit tests. Final stationary
camera/state evidence is saved in `run08_level/final_views/report.json`; the arm
is at the retreat pose with opening 0.4929 (about 34.5 mm modeled gap).
[Actual five-checkpoint image sequence](http://100.64.0.1:8090/analysis/labowner/20261012-005601-er-execution-4500f4ea.gif)
shows recorded hardware observations, not a continuous motion recording or a
predicted collision animation.

The requested next observation is an auxiliary overhead camera repositioned
roughly 30–50 cm away at an oblique angle to see both inner pads and the cap.
Camera repositioning remains pending; no further motion followed final review.
Its existing metric calibration is refused; use RGB qualitatively until a new
registration is accepted if metric placement is needed. Improve visibility and
re-localize before another approach. Height, physical contact and calibration
error remain distinguishable hypotheses; this empty closure does not prove a
calibration fault. No archived q or image point is a current command.

## Saved transverse and contact-face audit

The saved candidate65 CAD audit (`run08_level/transverse_pad_audit/`) checks the
previously untested transverse tool-x direction. The closest opposing flat faces
are 25.430 mm wide; the declared height-envelope centers have at least 8.900 mm
transverse margin. Their actual flat-face axial range is jaw-relative +4.778 to
+14.800 mm, unlike the earlier inferred symmetric pad span. The nominal center
projects within that face, while the 20 mm-height corner centers project outside
it. However, exact closing-direction rays still intersect the neighboring sloped
CAD surface, recessed only 0.382 mm per finger. Center exclusion from the flat face
therefore does not prove absent contact, and this audit does not identify a
transverse miss. Finite cap surface, orientation and actual compliant contact
remain unmeasured; no candidate or dispatch policy was changed by this audit.

## Unimplemented mid-move visual guard

A separate API gap limits response to target motion during a move. The current
`Arm.move_to` exposes no cancellation event; `stop_arm` sends a one-shot hold
without a stop latch or lease revocation, so a continuing stream may send another
command. The kit has a `clearance_guard.observe` hook, but hub `_stream` does not
pass it. A proposed public `visual_target_guard` would run background vision and
latch a fault for the existing 30 Hz observation loop to raise, hold and unwind
the entire move. This is **unimplemented**; a one-shot stop watcher is not an
equivalent substitute. Existing live torque/tracking guards remain active, but
the observed flask movement did not produce a load trip. A small light target
can move without the force-based guard detecting it.

## Porting

Supply hub root, arm and camera at runtime. Use only accepted camera calibration.
Re-measure the jaw, target and table on every new bench; never copy run01 poses.
The current capture/conversion supports raw or 90-degree clockwise camera display
orientation. The cap-height and diameter priors are specific to the stated
VIOLAMO T25 product and must be replaced or measured for a different object.

## Run09: preserve contact approach and add final jaw roll

The operator confirmed physical flask contact and asked to retain the successful
approach while changing the final finger orientation. Empty closure does not
erase that contact evidence. The auxiliary camera request was deferred. New
stationary frames, operator correction and orientation evidence are saved under
`run09_alignment/`; no hardware motion occurred during this follow-up.

The visible closing-axis projection is 6.36 degrees from the flask long axis.
The equal-height/table-parallel flask-axis hypothesis gives a desired transverse
closing axis, but it is not a full measured 3D flask pose. `derive_tool_roll.py`
converts that desired direction to equivalent signed mounted-tool-z angles:
−83.49 or +96.51 degrees at the current saved pose, with an unavoidable 5.23-degree
direction residual from current tilt; the previous close pose gives −83.51 or
+96.49 degrees and a 0.93-degree residual. See `run09_alignment/roll_directions.json`.
These are proposals, not clearance or hardware authorization. Align while clear
of the object, then retain the earlier approach with freshly measured anchors.

The lower controller source handles six joints. Hub translation motion holds
joint 6 fixed and the runtime profile excludes it, with a note asserting welding.
The physical reason for the exclusion remains unconfirmed; nonresponse alone
does not establish welding. The capability and conservative software-bound
audits are saved under `run09_alignment/`.

The public Hub now includes `Arm.plan_tool_roll(angle_deg, camera)` and
`Arm.roll_tool(angle_deg, camera)`. [roll_api/README.md](roll_api/README.md) describes
the reviewed patch, dense rotational sweep, refusal animation support, bounded
guarded segments, measured response checks and offline tests. The API does not
enable joint 6 or alter its profile. A disabled registered joint refuses before
camera, FK or dispatch work. The added per-joint/full-orientation checks run
between guarded segments, use encoder/FK feedback and are not a visual proof of
rotation. Actual wrist rotation and a completed grasp remain unverified.

## Run10: measured wrist response and internal correction

A user-authorized one-shot trial now establishes an actual retained joint-6
response: +0.05 rad requested, +0.0445931 rad measured; the other five joints
did not change. Native torque strikes were zero and peak joint-6 torque was
0.13993 Nm. The profile was restored after the trial. The original API stopped
on its stricter 0.005 rad endpoint check at a 0.0054069 rad residual, despite
passing its separate 0.5-degree orientation check. This was an endpoint-accuracy
refusal after physical motion, not a geometric refusal or native torque stop.
The encoder displacement persisted in a later stationary observation. The
literal welding assertion in the registry is contradicted by this result;
neither full-range drivability nor grasp success is established by it.

The original registry exclusion arose from a large zero/home move that failed
tracking on 2026-10-02 (commit `2e753b26`), not a documented physical fixation
inspection. Historical isolated +0.05 rad motion on September 20 and partial
motion noted on October 9 support the diagnostic; current measurements take
precedence. Commissioning remains scoped: enabling index 5 globally would also
change zero/home behavior, so the experiment restores the original profile.

Run10 files include `trial/report.json`, `published.json`, the actual feedback
plot and a clearly labelled two-photo GIF. The subsequent approximately 93.95
degree alignment **plan only** passed geometry with a minimum 62.738 mm clearance.
The user then requested self-correction inside the API; see the newer roll API
documentation and execution reports for its measured-feedback implementation
and validation. Do not treat this plan as executed movement.

The internal-correction implementation was then tested on the real arm with one
public API call. A brighter fresh view supported a revised manual body-axis
annotation (426,577) to (457,540), yielding +102.3235 degrees rather than the older
+93.9548-degree proposal. Neither is a full measured 3D object pose. The complete
fresh rotational sweep passed; no geometric rejection occurred.

The first segment moved 4.0210 degrees with 3.8500 degrees of underreach, and the
API automatically continued from measured feedback instead of requiring a caller
retry. The second segment moved only 0.3120 degrees for a roughly 7.665-degree
command. The API stopped on `insufficient_joint6_progress`. Joint-6 load peaked
at 1.6418 Nm; native torque strikes and native faults were zero. Later retained
rotation was 3.9849 degrees from this API call, q6=-0.93555 rad; the other five
joints were unchanged. The arm remained empty at the retreat pose and the flask
on the table. The current failure is poor wrist response, not geometric refusal
or an endpoint precision shortfall. Its mechanical/controller cause is unknown.
Do not increase gains or retry the same stalled direction without new evidence.

See `run10_roll/alignment_execute/report.json`, `alignment_after/report.json`,
`feedback_summary.json` and `feedback_actual.png`. Internal measured-start
correction is physically demonstrated, complete alignment/grasp is not. The
profile was restored and the lease released. The entire roll API suite passed
64 offline tests, including exact-distance equivalence and independent signed
correction/overshoot tests. Dense sweep evaluation was accelerated using exact
vertex deduplication and a mathematically conservative nearest-pair broad phase;
no collision margin or mesh coordinates were relaxed.

## Run11: operator-requested reverse-direction check

From the retained positive-roll stall at q6=-0.93555 rad, one public API request
for -0.05 rad produced -0.03965 rad (-2.2718 degrees) retained after settling.
All other joints were unchanged. The API performed two bounded deadband
backoff/reapproach cycles, then stopped on `correction_no_bounded_progress` with
a 0.5930-degree endpoint residual. All five guarded segments are included in
`run11_reverse/published.json` and its feedback plot. Peak absolute joint-6 torque
was 0.14185 Nm, compared with 1.64181 Nm during the previous positive stall; these
had different command amplitudes and are not a controlled torque-ratio estimate.
No native torque strikes/faults or geometric rejections occurred. The reverse
direction is demonstrably movable over this small interval. Direction-dependent
mechanical obstruction/travel limit or controller constraint is plausible, but
its cause and the full reverse range remain unestablished. Do not label this a
verified mechanical endpoint or disable a limit. Final q6=-0.9752 rad, empty jaws
at the retreat pose, flask on the table. The temporary profile was restored.
