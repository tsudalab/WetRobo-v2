# capture-plan-and-approach

**Status: tried**

Entry carry/bring-culture-bottle-front/scripts/move_and_plan_grasp.py::capture_plan_and_approach, CLI --selections. Imports capture_views.capture_and_triangulate then calls existing plan_landmark_and_move with approach phase; internal measurement handoff and single durable stage result with all measurements/image links. Runtime session configuration and current scene selections; lower stages independently reusable.

## Measured results

654/655/657 actual approach plus capture8.246/8.276/8.302s; residual1.406/9.822/6.942mm.113 relevant offline tests pass. Absolute triangulation39.2mm ray disagreement retained as rejected; relative displacement remains hypothesis.660 actual body closure missed, opening0.00142857; no transfer.

## Verdict

Approach composition executes; contact correspondence remains unproven. Do not promote as successful grasp/transfer or ten-second leg.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): Commit cb129b0f4;15 new robot-free tests,38 related pass. Actual camera/planner integrated trial composed113_preview completed3.011s, ray residual2.716mm per view, preview_only, no motion. Marked head/side images inspected: both identify newly displaced larger flask red cap. Physical approach validation not yet completed.
- 2026-10-24 (labowner, verdict): Use this entry for subsequent capture/measurement/approach trials. No promotion: user#255/#259 requires actual integrated approach success. Current grasp goal remains unmet after separate approach111 pushed flask; retreat112 left open empty fingers clear. Preserve lower underreach/interruption/unknown outcome, reject failed measurement, no automatic retries.
- 2026-10-24 (labowner, results): 48 related hardware-free tests pass. Trial121 corrected50mm hover completed17.796s,2.14mm residual andgoal_unconfirmed. Trial123 fresh tool/target corrected pad-centre approach0mm completed17.926s,2.48mm residual,goal_unconfirmed. Actual images showed unchanged larger flask body; cap partially occluded. Bounded reviewed closure124 was EMPTY(.0014 matches baseline), proving visual closure hypothesis insufficient.125 retreated closed empty hand about58mm;127 reopened. No grasp/transfer success and
- 2026-10-24 (labowner, verdict): Experimental alignment aid only. Do not repeat123/124 geometry from ray consistency. Investigate actual finger-gap location/depth; hidden cap projection and manually selected midpoint were insufficient. Do not relax native reach or observation gates.
- 2026-10-25 (labowner, results): Earlier121/123 approached but close124 empty. This turn130 tool selection rejected9.915mm rays.132 pushed target,135 pointing attempt interrupted by native0.15rad segment bound and displaced target; both recovered upward. Native opening measurement137 distinguished actual moving pads from static housing. With these138 selections, hover139 reached visibly aligned25mm hover without target displacement,17.600s/residual2.05mm(goal_unconfirmed). Subsequent guarded descent140, fresh relocalized contac
- 2026-10-25 (labowner, verdict): Use actual open/closed finger correspondence, not arbitrary silhouette extremes. Preserve unconfirmed native tolerances and reobserve any displaced target. Do not promote failed approaches or claim10second transfer.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-25.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/bring-culture-bottle-front/scripts`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 2 in `api/carry/measured_grasp_plan_composition/code/`, 2 in `api/carry/reviewed_grasp_sequence/code/`, 2 in `api/carry/move_and_plan_grasp_composition/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (labowner): what (as this caller put it): Entry carry/bring-culture-bottle-front/scripts/move_and_plan_grasp.py::capture_plan_and_approach. Optional tool_selections now triangulates actual tool on same captured frames via imported existing triangulator, then existing plan_from_landmark computes bounded runtime model-minus-observed tool translation. Default legacy behavior remains; same pose/open arm/same frames/unchanged pointing/freshne
- 2026-10-24 (labowner): what (as this caller put it): Existing capture_plan_and_approach imports capture_and_triangulate, same-frame observed tool landmark measurement, plan_from_landmark and move_reviewed. Current open hand/pose/frame freshness, correction bound and native guards retained. Runtime selections, no stored run pose.
- 2026-10-24 (review, from a session): (capture-plan-and-approach) tried: Preview113 took 3.011 s and preview117 2.988 s without motion; 38 related tests passed. The observed-tool extension passed 48 related tests and executed approaches121/123 in 17.796/17.926 s with 2.14/2.48 mm residuals, but closure124 reached the empty baseline 0.0014. No promotion was requested for the failed grasp extension. Reuse the composition for capture and planning, but do not treat its current fingertip/cap triangulation as validated pad-overlap evidence. Use instead: actual-moving-finger-review.
- 2026-10-25 (labowner): what (as this caller put it): Existing move_and_plan_grasp.capture_plan_and_approach extended with same-frame object/tool relative correction using imported relative_point_delta and move_capture_and_mark_event, current runtime vertical and full-orientation public paths. Reuse audit compared shared script and point-tool-down; no replacement controller.
