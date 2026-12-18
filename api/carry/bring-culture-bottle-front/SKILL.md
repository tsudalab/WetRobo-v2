---
name: bring-culture-bottle-front
description: Retrieve an upright culture-medium bottle using measured imagery, guarded cap grasping, payload carrying and independently reviewed supported release.
---

Supported release can also use the checked same-landmark alternative in
`carry/bottle_to_front/release_supported.py`: provide `--supported-landmark`
and `--current-landmark` with consistent multiview reports and explicit visual
support review. Both reports need at least two rays and residuals below 5 mm;
the current capture must be fresh. The same landmark's vertical height must be
within 5 mm of the independently image-confirmed supported baseline, with
comparable upright orientation. Actual base contact, clear footprint and no
other support must also be visible. Matching height alone is never sufficient.
Run05 confirmed release and subsequent stability in all three views with a
-0.704 mm landmark height difference. No current coordinates are replay targets.

# Status

Live delivery completed on 2026-10-19: the bottle was lifted, carried toward the
arm, placed upright behind the adjacent box, released and independently observed
standing after empty-hand withdrawal. This is a reviewed workflow, not an
autonomous delivery skill or certified replay.
Evidence and executable adapters are in `carry/bottle_to_front/`.

## Operator correction on resumption

The operator explicitly clarified that lifting load is expected and that the
cable bundle is distant. Use the normal public payload-motion workflow for a
reviewed lift/carry, retaining absolute torque, tracking, workspace and lease
guards. `tabletop_contact` is an additional contact-search baseline-rise monitor;
applying its approach phase during lifting caused the earlier false stops.
`move_reviewed.py --motion-phase payload` and `execute_lift_escape.py` now use
the normal public `Arm.move_to` payload path. No absolute limits are changed.
Cable proximity still receives image review, with this operator assessment as
evidence; it is never reclassified as robot self geometry.

Resumption adapters: `execute_reviewed_payload.py` checks every below-margin
native/articulated point against explicit carried-object/authorized-region boxes,
requires whole-object sweep evidence, and calls normal public `move_to` without
the approach-phase load-rise monitor. `recover_payload.py` calls only public
`recover_joint_bounds` with a fresh held-object sweep review. A recovery's immediate
`recovered` flag is not enough: inspect the final settled image/feedback, because
the wrist can relax outside its range after `hold`. In this episode the public
inward margin needed adjustment after measured relaxation, without changing any
absolute guard or commanding a joint goal directly. Grasp114 was registered on
tag10 after verified lifting; the measured tag-to-jaw offset was69.8mm.

`carry/bottle_to_front/recover_payload.py --capture-all` returns the shared
all-camera snapshot in the recovery receipt, avoiding a separate capture command.
Inspect all panels and settled feedback before continuing. Run11/held_bounds11
used a reviewed0.04rad inward margin after0.03rad underreached: q5 settled from
1.20428to1.18908rad with retained supported cap attachment. This margin is measured
episode evidence, not a reusable default; native limits remain unchanged.

# Procedure

For `move_and_plan_grasp.py` followed by `reviewed_vertical_move.py`, use
`scripts/reviewed_grasp_sequence.py` on the next applicable trial. It imports the
existing APIs, pauses at actual image review, then resumes once against the same
evidence and current measured arm state. Both stages share one result containing
their original decisions, numbers and image links. See
[reviewed grasp sequence](references/reviewed-grasp-sequence.md) for Python/CLI
arguments, review thresholds and interruption handling. Robot-free tests passed;
combined live validation and promotion remain pending. Do not repeat an approach
solely to validate this wrapper when an object is already being carried.

For a fresh capture followed by landmark approach, use
`scripts/move_and_plan_grasp.py --session setup.json --selections current-points.json
--output new-trial --lifts .04 --authorization 'Current scene reviewed'`.
The `capture_plan_and_approach` entry imports `capture_and_triangulate` and calls
the existing `plan_landmark_and_move`, handing over the measurement internally.
Approach phase is fixed; arm/camera setup stays in the session. Default is preview;
`--execute` retains current review and native guard requirements. The top-level
receipt includes both stages and original images, preserves interrupted/unknown
outcomes, and never retries. Use this entry for subsequent capture/approach trials.
See [capture/approach composition](references/capture-approach-composition.md) for
thresholds, output paths and evidence. Its live camera/planner preview succeeded,
but physical approach validation and promotion remain pending.

The same `scripts/move_and_plan_grasp.py` also exposes
`plan_landmark_and_move(session=..., measurement=..., output=..., lifts=...,
tilts=..., yaws=..., candidate_index=0, motion_phase=..., authorization=...,
execute=False, max_measurement_age_s=120.)`. CLI example:
`--session setup.json --measurement current-landmark/report.json --output trial
--lifts .03 0 --motion-phase approach --authorization 'Current scene reviewed'
--execute`. It imports `plan_from_landmark.plan_from_landmark`, then
`move_reviewed.move_reviewed`, handing the selected candidate over internally.
The default session `keep_axis=true` retains the freshly measured tool axis;
tilts/yaws apply only when `keep_axis=false`. Session arm/camera/roots/solver are
configuration, never stored run poses. Each measurement must contain a reviewed
robot-frame point, consistent rays and fresh view timestamps; the age is checked
both before planning and before dispatch. Re-measure moved/occluded objects;
timestamp freshness alone cannot establish identity or attachment.

The combined `result.json` includes both lower reports, verdicts, numbers,
timings and image links. It never retries. `needs_image_review` only means a
settled command reported reaching its goal; inspect the new images before any
grasp or claim of task success. Underreach, guard interruption and capture errors
remain distinct. `motion_outcome_unknown` after dispatch requires inspecting the
arm and durable lower receipt; do not replay automatically. Existing output
directories are refused. Robot-free tests cover handoff, rejection, freshness,
underreach, guard stops, and exceptions after possible motion. This new entry
requires a successful live integrated trial before promotion.

On 2026-10-24, `microscope_to_table_20261024/composed24` and `composed27`
ran the new entry through fresh landmark planning, guarded movement and all-view
capture in 30.06 s and 34.02 s. Both retained native `within_tolerance=false`
(3.14 mm and 9.00 mm residuals) as `goal_unconfirmed`; no exact goal attainment
is claimed. Reviewed fingers after composed27 permitted close29 (27 mm opening),
and lift30 imagery verified the same complete flask rose from the microscope
stage. This verifies a useful integrated approach continuation, not automatic
grasp certification, table placement, or a clean replay. See
`references/landmark-composition-live.md` for evidence and limits.

`scripts/move_and_plan_grasp.py --session setup.json --points points.json
--output trial --distance-m .04 --motion-phase empty_free
--authorization 'Reviewed current empty upward move' --execute` combines
`plan_vertical_translation.plan_vertical_translation`,
`move_reviewed.move_reviewed`, and `measure_and_plan_grasp.measure_and_plan_grasp`
by importing their functions. The translation candidate and output folders are
handed over automatically. Session setup supplies arm, camera, solver, and
optional `grasp_lifts`/`grasp_yaws` (both default to `[0]`). Per-trial displacement,
yaw, pointing change, motion phase, review, measurement points, source target and
grasp tilts remain arguments. Without `--execute` it previews without moving.
`result.json` combines all stage verdicts, timings, measured feedback and image
links, including partial results after interruption. It does not retry a failed
move or execute the next grasp. Measurement points must identify the target in
the post-move frame; when the object moves, confirm the returned raw image before
using those candidates. Do not infer contact from a planning result.

`scripts/measure_and_plan_grasp.py --session setup.json --points points.json
--output run` imports and calls `measure_scene.measure_scene`, then
`plan_grasp.plan_grasp`. The setup holds hub/workspace roots, camera, arm, solver
and any explicitly reviewed jaw-shift hypothesis. Per-call lifts, tilts and yaws
remain arguments. Supply `--target source/report.json` to measure a destination
and automatically hand it to the planner as destination support. `result.json`
contains both stage verdicts, numbers, candidate paths and original image links.
It is read-only; a candidate is not evidence of contact or permission to grasp.

All path adapters honor the hub's runtime `clearance.path_check_enabled()`.
When false, neither native nor articulated point-cloud collision checks run;
the articulated adapter retains nominal intermediate workspace-box checks.
Self-mask segmentation is skipped because it only serves collision filtering.
Torque, tracking, workspace, lease, grasp and actual support checks remain.
When enabled at another site, the normal geometric checks apply again.

1. Read runtime arm/camera facts and the empirical-image-calibration prerequisite.
   Reuse accepted calibration with passing physical checks. Acquire your own lease.
2. Locate the bottle and destination anew. Prefer its tag when visible; check again
   after moving it because the tag may become visible. Transparent-body depth is
   not a bottle center. Inspect the neck: do not assume a cap seals the opening.
   Audit several depth cells across the opaque cap rather than one point near its
   edge. On resumption a 0.797-m single-point return was background; the visible
   cap cells clustered at 0.690--0.707m. An in-place close was empty despite RGB
   overlap, confirming that the large jaw/target depth discrepancy mattered.
3. Use `measure_scene.py`, `search_destination.py`, and `plan_grasp.py` to create
   pose hypotheses from current measurements. Candidate coordinates are run artifacts,
   never reusable destinations. A table-plane ray intersection still needs footprint
   and whole-object clearance review.
4. `move_reviewed.py` performs fresh public path and articulated checks, dispatches
   one public Cartesian command with phase-appropriate monitoring, holds, and publishes
   settled imagery. Review each stop before replanning. Named contact exclusions must
   match the user's scope; permission to move a box does not cover cables or the base.
5. Review each finger and depth correspondence before `close_reviewed.py`. Use the
   one-second public closure. Aperture alone does not prove a lifting grasp.
6. If lifting stops, distinguish expected payload load from external contact and
   inspect the actual public refusal before replanning. Keep core guards unchanged.
   A table-supported translation is an
   alternative only after verifying upright support and the swept bottle/box envelope.
   Preserve observed height; choose pointing from the current attachment orientation.
   Small angular errors are hypotheses until the next real image confirms the bottle.
7. Stop pushing a neighboring box before it reaches other equipment. Replan around
   it or release and regrasp. Recheck joint limits after stops: releasing a supported
   object may itself return a gravity-deflected wrist inside its range.
8. `place_contact.py` performs a bounded public descent and saves load onset and
   settled imagery without releasing. A load event alone does not certify support.
   Match actual descent against expected support arrival, and measure tag height
   against a same-episode supported reference, with upright pose, clear footprint
   and tool clearance reviewed independently. `release_supported.py --contact-report`
   checks this evidence before opening; it requires fresh explicit
   upright/base/stability/opening review, image hash and matching joint/aperture state.
   Verify the released object remains upright, then withdraw and park the empty arm.

# Geometry review

Inspect exact saved nearest points. A missed neck mask is intended target contact;
a nearby cable is a different obstacle. Do not label a cable as robot self geometry.
An empty escape from an already occupied planning margin may use the existing
`clearance_retreat.clears_occupied_margin` criterion: positive initial clearance
increases until the ordinary margin, then remains clear to a well-cleared endpoint.
Both native and articulated samples must pass. Hardware guards are unchanged.

The earlier `execute_lift_escape.py` trial applied this geometric criterion for a reviewed
vertical bottle envelope, with at most a 10-degree orientation hypothesis. Native
clearance increased from19.48 to40.81mm and articulated clearance from19.88 to48.08mm.
The earlier physical lift stopped on the contact-phase load monitor. After the
operator's correction, payload adapters use normal guarded public motion instead.

# Last task outcome

The earlier session moved the bottle away from the power strip but stopped short
of delivery because the extra approach-phase load monitor was applied to lifting.
The operator clarified that payload load is expected and the cable bundle is distant.
Core torque, tracking, workspace and lease guards remained unchanged throughout.

The resumed run measured opaque-cap depth, corrected the approach and achieved
grasp114 (opening ratio 0.6471). Actual lifted-bottle imagery verified the grasp;
it was registered on tag10. Public segment-size refusals and wrist settling required
fresh replanning and public joint-bound recovery. Carry140 and carry146 transported
the upright bottle toward the arm. A farther destination was unreachable in the
current five-driven-joint configuration; no rejected candidate was dispatched.
An unrelated small flask near the first descent path was retained as an obstacle;
the bottle was shifted left to clear it.

Placement155 detected load after 5.654 mm of descent. The contact detector classified
this as an unclassified load event, not certified table contact. Independent tag
height was within 1.61 mm of the same-episode table-supported reference, matching
the reviewed 5--25 mm arrival interval and upright footprint on the table. The box
partially hid the bottom, so release relied on this combined evidence, not a claim
that the entire base was visible. Release156 opened to 0.9771. Empty withdrawal158
left the bottle visibly upright and unchanged; the gripper cleared it by about
60 mm. Saved pre-park imagery159 confirmed continued independent support.
Public park160 folded the empty arm back without error; its exact-zero flag was
false with a 0.0546-rad worst settled residual, so exact zero is not claimed.
The final image still showed the bottle upright in the same place. Python
compilation passed for all eight changed/executed motion and cleanup adapters;
the physical run supplies the grasp, carry, release and withdrawal verification.

# What depends on this bench

Single side-camera visibility, current mounting, neighboring box, table plane, and
five driven joints affected the trials. Read all geometry and limits at runtime.
Image boxes and 60--100-mm segment bounds in this episode are reviewed hypotheses, not
transferable calibration or universal robot parameters.

# Fast start in a new place

The existing `scripts/move_and_plan_grasp.py --selections OBJECT_POINTS
--tool-selections TOOL_POINTS --relative-target-offset-m OFFSET --duration-s SECONDS`
extends `capture_plan_and_approach` for observed object/tool relative correction.
It imports the existing same-frame capture/triangulation, `relative_point_delta`
and `move_capture_and_mark_event`; the public path preserves measured orientation.
Use `--session SETUP --output NEW_RUN --authorization REVIEW` and add `--execute`
for motion. Without `--execute` it previews only. Vertical and starting pose come
from the current arm, while landmarks and offset are explicit current-run inputs.

The 2026-10-25 reuse audit compared the shared script and `point-tool-down`.
Neither supplied this observed relative-landmark handoff. Absolute ray disagreement
remains in the combined receipt: subtracting two estimates does not establish
metric accuracy or contact. Real approach trials654/655/657 retained approximate
orientation and returned all-camera images; none proves a grasp or ten-second
transfer. Do not promote this extension on those approach results alone.

Check calibration and capabilities; inspect tags and neck; measure support and goal;
preview approach and full object route; review both fingers; close; verify supported
translation or actual lift; release only after support review. A clean new-site replay
has not yet been measured, so no setup-time or success-rate claim is made.
