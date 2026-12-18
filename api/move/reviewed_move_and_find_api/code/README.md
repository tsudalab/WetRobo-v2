# Top-down cap rotation trials — not yet completed

Use `turn_and_review.py --session SESSION --angle-deg ANGLE --review REVIEW`
for subsequent trials. It keeps common policy and attachment history, delegates
to the existing guarded turn plus integrated all-camera capture, and returns one
structured result. See `skills/reviewed-cap-turn/SKILL.md`; do not manually chain
a new capture after a current returned snapshot. Seven offline tests preserve
partial/failure results, actual image review and no duplicate dispatch.

## Run11 continuation,2026-10-22

The requested journey is360degrees in one direction followed by360degrees back.
Small alternating bottle strokes cannot satisfy it. Empty wrist resets never
count. The cap is intentionally fixed; whole-bottle co-rotation is desired.
`rotation_journey.py` audits ordered actual encoder travel plus a separate body
attachment image review. It rejects duplicate strokes, empty resets, early
reversal and non-finite measurements. `run11/journey.json` is the live manifest;
full720degrees is not completed.

Subsequent reviewed trials used10.5degrees then12degrees for near-down acceptance
after measured postclose settling (the latter measured11.887degrees). These are
explicit per-trial task tolerances, not a new default or permission for side
grasping. Every actual contact still needs all-camera verification. The adapter
now reports the measured pointing angle on refusal and preserves the configured
camera order in the combined snapshot. Empty resets remain excluded from travel.

Initial negative strokes measured28.025 and29.472degrees with visible body
co-rotation. The first stopped on a20mm geometric margin; the second on task
precision (about1.35degrees and4.62mm), not overload. After independently
reviewed supported release, `rewind_empty_wrist.py` used one public angle-goal
call to return the open wrist47.887degrees, reached=true, without rotating the
bottle. All3post-reset views showed the supported bottle unchanged. No lifting
was necessary for this open-jaw reset. A reviewed5mm planning margin was used
without excluding the bottle from the sweep. This does not certify other poses.

`TopGrasp.review_current_pose()` then began a new all-camera finger review
without redundant approach motion. The second grip closed to0.6429 aperture.
The following negative48degree request advanced13.650degrees and visibly turned
the bottle before about1.3degree held-joint settling exceeded the explicit
1degree task threshold. A newly reviewed2degree/8mm ceiling is supported by the
public roll API; defaults and native guards remain unchanged. Continuation
requires fresh attachment/scene review, not automatic retry of guard faults.

Three useful one-call entrypoints now retain post-action images:

- `turn_supported_cap.py`: bind actual per-camera review, public angle goal,
  hold, restore temporary profile and return a three-camera snapshot.
- `rewind_empty_wrist.py`: reviewed supported release evidence plus actual open
  pose, bounded empty reset, profile restoration and three-camera snapshot.
- TopGrasp CLI `close --bind-reviewed-interpretation --capture-after`: bind the
  supplied judgments, close through existing contact gates and capture all views.
- `release_supported.py --capture-all`: retain its independent support gates,
  open and capture all runtime camera views in the same call. Verified in
  run11/release2; the bottle remained standing with fingers visibly separated.

None of these APIs automatically understands image contact. The caller must
inspect every camera and supply current evidence. Declared joint travel remains
the conservative existing temporary range, not a measured mechanical fullrange.
The positive wrist response plateau observed around-0.94rad also occurred empty;
it is an observed directional limitation, not a proven mechanical end stop.
Runtime measurements determine resets; these historical angles are not targets.

The live hub already contained an unrelated home/camera waiver before this work.
It was neither used nor modified in these trials and is excluded from the
proposed precision/margin patch. Side and head registered calibrations are used;
RealSense contributes RGB only while its calibration is refused.

### Fast start in a new place

Read runtime arm/camera capability and accepted transforms; acquire an own lease
without startup movement if already holding an object. Locate the cap freshly.
Use TopGrasp to check down direction and both fingers separately in all available
task views. Call the turn adapter once and inspect actual post-turn body images.
If wrist travel requires regrasp, verify support, open, inspect the entire empty
sweep and use the reset adapter. Review both fingers anew before closing. Track
each verified loaded stroke in the journey manifest, excluding resets. Native
faults require diagnosis. No uninterrupted full journey or new-bench runtime has
yet been measured.

## Run02 continuation, 2026-10-21

Operator requirement: lid opening and closing must be directly above the target.
Downward direction, above-target centering and opposing finger placement are
independent checks. All captured task views must be inspected, particularly at
final alignment; one convincing camera cannot override another showing a miss.
The resumable `skills/grasp-from-above` API implements these gates. Fifteen
offline tests pass; its completed grasp behavior is not yet physically proven.
Commit df350df2e was submitted for promotion as 20261021-labowner-7d1c27.

The first live top-down approach reached 0.952° measured pointing error and
2.41 mm goal residual, but moved the bottle and missed the cap in side and
RealSense images. Closure was refused. Neither pointing nor model jaw position
established a real grasp. Subsequent oblique repositioning approach also lacked
opposing-pad evidence, so the hand stayed open and retreated.

Accepted camera calibrations passed independent checks and were not changed.
Head cap depth differed by about 0.12 m in robot z from head/RealSense ray
triangulation. That pair's ray residual was 0.54 mm; a later visible side/RealSense
pair gave 0.68 mm residual. These are correspondence consistency checks, not
absolute physical accuracy. An earlier occluded side landmark failed and was
excluded. The actual top-grasp plan from the new localization reached the
current q5 planning limit; this is not a measured mechanical stop.

`run02/local_calibration` collected four empty-tool motion samples. After sample3,
q4 changed by 0.00185 rad during the next preflight, which refused before dispatch.
The original sample is preserved as `pose3_before_settled_refresh`; a fresh image
and state replaced it for fitting, with explicit provenance in
`sample3_refresh.json`. The original feature fit failed; reviewed correspondence
seeds and additional candidate features produced 1.417 px held-out error without
changing tracking acceptance. The actual independent image-goal validation then
failed: 2.656 px goal error, 2.917 px frozen prediction error, criterion 2 px.
**Do not use this map as validated or claim that calibration completed.** All
sample and verification images were inspected. Its tracked front-pad anchor is
a visual hypothesis, not a certified physical jaw center.

Comparison sheets retain source images and optionally include original-pixel
detail crops. One sheet composed in 0.191 s; separate-view versus combined-view
review latency has not been measured.

The fresh negative wrist qualification measured -0.04245 rad with the other five
joints unchanged. One public `roll_tool_by(-45)` call subsequently achieved
-44.158°, leaving -0.842°. It returned `reached=false` after
`correction_no_bounded_progress`, in 97.430 s with nine attempted internal
segments. Final q6 was -1.99854 rad; other five joints and aperture were unchanged.
The temporary commissioning profile was restored. This is measured empty-tool
travel, not a physical hard-stop measurement, full-range qualification, continuous
360° capability, or bottle rotation. Fresh head/side/RealSense images showed the
empty gripper separate from the upright, supported bottle.

Public parking ended stationary and clear of the bottle. Its native exact-zero
result remained false, with maximum driven-joint residual 0.0544 rad; do not
record exact zero as reached. The final three-camera images show an empty open
tool and the bottle supported upright with its cap still present.

## Run01, 2026-10-20

Requested outcome: grasp the culture-medium bottle cap from above and rotate it
360 degrees in place. **Not achieved:** no closure on the cap and no cap rotation
were executed. Empty-wrist rotation is separate evidence, not task completion.

## Configuration, observations, hypotheses, unknowns

- Current normal control excludes joint 6. That is a configuration fact, not a
  mechanical lock. The existing temporary commissioning procedure restored the
  original profile after every isolated wrist trial; native guards remained on.
- `run01/qualify_positive/report.json` measured +0.04684 rad isolated wrist
  response. `run01/qualify_negative/report.json` measured -0.04399 rad. The other
  five joints were unchanged in those qualification measurements.
- `run01/empty_roll60/report.json` requested +60 degrees with an empty hand and
  measured approximately +44.7 degrees before insufficient-progress refusal.
  This establishes neither a mechanical end stop nor a verified 360-degree range.
- `run01/vertical_contact/report.json` stopped at the public joint-segment limit.
  `run01/vertical_contact02/report.json` stopped on the additional approach-load
  monitor (joint 2 rise about 1.3844 Nm). Both trials kept the hand open.
- Local image-motion calibration had a 1.074-pixel offline holdout error, but its
  actual movement validation in `run01/local_map/validation04` failed the
  unchanged 2-pixel criterion: 2.632-pixel goal error, 2.492-pixel prediction
  error. Do not treat that map as validated. The accepted global camera transform
  was not changed.
- `fit_cap_axis.py` estimates a cylindrical axis from reviewed opaque depth cells
  and a manually reviewed silhouette width. Its 23.30-mm fitted radius and
  2.064-mm fit residual are model outputs, **not independently verified cap
  dimensions or grasp-centre accuracy**. `target_from_cap_top.py` likewise records
  seating depth explicitly as a hypothesis.
- The revised approach in `run01/axis_fit_contact/report.json` completed without
  load fault, with 5.17-mm reported position residual and 4.5-degree axis error.
  Actual imagery showed the bottle displaced sideways and the cap outside the
  fingers. This is a failed pre-grasp, not a successful top grasp. The hand stayed
  open. The first retreat plan was refused before motion. The revised
  `run01/retreat3/report.json` passed the existing increasing-clearance review
  and completed without a load fault (3.21-mm endpoint residual). Its image
  shows the empty fingers clear of the cap and the bottle still upright.
- Public `park` folded the empty arm and stopped without an exception. Its
  zero-pose tolerance was not reached: maximum driven-joint error 0.0537 rad
  (`run01/park/report.json`). Do not record exact zero as achieved. The final
  image shows the bottle upright and separate from the gripper.

The unresolved issue is alignment of the actual opposing finger surfaces and
the cap axis during approach. A model/camera mismatch is a hypothesis; these
images do not establish its cause. Before another cap approach, verify the
actual jaw centre and closing direction against imagery, update the displaced
target, and obtain a passing independent movement validation. Retrieve successful
and failed wrist trials separately before planning any bounded loaded rotation.

## Reusable diagnostic code

All four Python entry points have `--help` and perform no motion merely when
listed or inspected. `target_from_cap_top.py` and `fit_cap_axis.py` are read-only
hypothesis builders. `finish_local_map.py` invokes the existing guarded physical
validation workflow and therefore requires an owned lease and fresh reviewed
inputs; it is not an offline analysis command. See its validation report before
using any fitted map. `select_retreat.py` only adapts a reviewed search result
to the existing fresh-preflight input schema. No workflow here certifies the
requested cap rotation.

Full observations remain under `run01/`; images and arrays are local artifacts
excluded by the repository's existing ignore rules. Do not replay recorded
coordinates. Re-measure the current scene and use runtime arm geometry.
