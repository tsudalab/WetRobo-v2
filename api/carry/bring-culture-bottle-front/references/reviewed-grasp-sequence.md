# Reviewed grasp planning followed by vertical movement

Entry: `scripts/reviewed_grasp_sequence.py::reviewed_grasp_sequence`.
Created 2026-10-24 after `find_api` searched the full catalog, including the
workspace, hub, methods/knowledge, pending promotions and experiments. The exact
two-stage composition had no hit. The implementation imports the existing
`move_and_plan_grasp` entries and `reviewed_vertical_move`; it contains no copied
planner, controller, calibration or capture implementation.

Use this entry for the next applicable approach followed by descent/retreat.
It accepts all three existing first-stage sources: `measurement`, `selections`
(capture and triangulate internally), or `points` (translation and grasp preview).
The `first` dictionary contains the corresponding existing function's keyword
arguments, including authorization, lifts, tilts, yaws and motion phase where
supported. Its `output`, `session` and `execute` come from the combined call.
Common runtime setup remains in the existing flat session JSON. The second
camera defaults to `head`; `vertical_camera` in setup can change it on another
bench. There are no stored run poses, target coordinates, angles or run paths.

```python
from reviewed_grasp_sequence import reviewed_grasp_sequence

result = reviewed_grasp_sequence(
    session="setup.json", output="new-trial", execute=True,
    first=dict(selections="current-target-points.json", lifts=[.025],
               authorization="Current target and approach reviewed"))
# Inspect result['images']: actual target, both fingers, attachment and route.
# Only a settled first motion with post-motion images permits continuation.
result = reviewed_grasp_sequence(
    output="new-trial", resume=True, execute=True,
    review_token=result['review_token'],
    scene_review="Actual post-approach images reviewed; intended descent clear",
    vertical=dict(distance_m=-.025, motion_phase="approach"))
```

The numbers above are example caller arguments, not measured recommendations.
Choose the second distance, lateral delta, pointing change and motion phase from
the actual first-stage images. `payload` requires a visually verified attachment;
aperture alone cannot establish one. Do not silently chain retreat or approach
after a guard stop, displaced target or unresolved dispatch.

CLI uses the same entry twice across the image review boundary:

```sh
python carry/bring-culture-bottle-front/scripts/reviewed_grasp_sequence.py \
  --session setup.json --first first-arguments.json --output new-trial --execute
python carry/bring-culture-bottle-front/scripts/reviewed_grasp_sequence.py \
  --output new-trial --resume --execute --vertical vertical-arguments.json \
  --review-token TOKEN_FROM_RESULT --scene-review 'Actual post-move scene reviewed'
```

Without `--execute`, the first stage previews and cannot be resumed as if motion
had occurred. Both real stages update the same `new-trial/result.json`: full
lower reports, verdicts, measured residuals, images, stage timings and unknown
motion flags. First-stage evidence lives under `first/`, second under `vertical/`.
An existing output cannot start again. Resume holds a process lock and persists
dispatch intent before calling the lower API. A crash or lost reply never causes
automatic motion replay. `goal_unconfirmed` remains in its original stage even
if visual review permits a continuation from that measured pose.

Named continuation thresholds are `max_review_age_s=120`,
`max_pose_change_rad=.0015`, and `max_gripper_change=.01`. They must be finite and
positive. The bound review token refers to the complete first-stage report;
continuation reads current arm feedback and compares identity, joints and
aperture to the measured settled state. The lower vertical API captures and
plans again from current state and retains its lease/native guard checks.
Unchanged joints do not prove an unchanged object: interpreting the actual images
is still the reviewer's responsibility. Stale images or changed state require
fresh observation and replanning, not relaxed thresholds or receipt editing.

Qualification: robot-free tests cover import dispatch, source handoff, underreach,
single receipt, preview/rejection/stop gates, stale review, changed state,
concurrency, exceptions and replay prevention. No combined live success has yet
been established. Do not request promotion from tests alone (#255, #259).
Existing successful separate lower-stage trials are not combined-API evidence.

Live attempt `microscope/microscope_to_table_20261024/sequence153/result.json`
used this entry for both stages on 2026-10-24. The first stage took 23.523 s;
after actual head/side review, the vertical stage took 14.093 s. Native residuals
of 2.47 mm and 2.15 mm remain `goal_unconfirmed` in the single receipt.
The final images showed the flask displaced during descent, so no closure or
successful contact was claimed. An empty upward retreat followed. This is live
partial execution evidence, not successful qualification or promotion evidence.
Re-localize after displacement; old target selections are invalid.
