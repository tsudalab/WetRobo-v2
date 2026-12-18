# camera_near_flask_microscope_preflight

**Status: interrupted**

Fresh foreground-flask cap/support measurement and coupled upright/flat microscope placement endpoint searches through native public pose prediction; source identity distinguished from small microscope-side flask.

## Setup

2026-10-18 run02: registered side camera physical checks accepted, measured target cap and support plane, own arm1 lease, five-axis public adapter. Initial target remained upright; lower body clipped.

## Measured results

Numerical cap-orientation audit accepted 7 of 22 sampled endpoint candidates with 10 degree elevation margin, under an explicitly hypothetical initial upright cap axis; no loaded motion certified. Empty approach reached cap vicinity with 14.14 mm residual and one-sided image alignment. No target closure or lift occurred. Local image-calibration collection refused before motion. Reviewed empty upward retreat executed with 2.52 mm endpoint residual, cap unchanged. Native mount diagnostic (record=false) returned 165 degrees versus existing 42.104; overlay still mismatched, so not installed. Task incomplete.

## Verdict

Unresolved physical gripper/model correspondence and inability to validate near-target and loaded paths. Do not replay coordinates or infer a verified grasp. Preserve cap-not-down constraint for resumption.

## Earlier results and verdicts

- 2026-10-18 (labowner, verdict): Task incomplete. Missing full-object geometry is unresolved; obtain full view of foreground source before fresh envelope/footprint/loaded-route checks. Endpoint feasibility is not motion authority. Empty-arm parking underway; no success submission.
- 2026-10-18 (labowner, results): Table/base independent checks pass (3.61 degrees and 86.64 degrees); anchors agree 1.3 mm/0.1 degrees. Cap point [0.03737,0.21231,0.53752] m, depth p10-p90 0.43289-0.43733 m. Support-based upright cap-height hypothesis145.64 mm, stage offset MAD2.81 mm.17 numeric source cap candidates. Upright optimization retained16-47degree errors and invalid poses.438 workspace-admissible flat endpoint predictions produced22 candidates within15degrees of horizontal long-axis hypothesis; assumed80mm cap-to-cen
- 2026-10-18 (labowner, verdict): Task incomplete: full source bottom/lower-body geometry remains outside the only available camera view. Whole-source SAM box reaches x719 of720.22 numerical flat-placement endpoint candidates are hypotheses, not loaded-route or support certification. No source contact/grasp/lift. Empty arm parked and stationary, opening0.9914, exact-zero worst driven-joint residual0.05341rad. Lease released. Obtain full source view, then remeasure and continue original microscope-placement task; no success submi
- 2026-10-18 (labowner, setup): microscope/camera_near_flask/run01. Runtime registered side calibration; own arm1 lease. Native zero/home and one audited empty-tool upward view-clearing translation only.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/camera_near_flask`; left behind: run01/baseline/frame.npz, run01/baseline/raw.png, run01/baseline/upright.png, run01/clear_observation/frame.npz, run01/clear_observation/raw.png, run01/clear_observation/upright.png, run01/park/after.png, run01/park/before.png, run01/source_measure/regions.png, run01/stage_clear_detail.png, run01/stage_detail.png, run01/stage_measure/detail.png, run01/stage_measure/regions.png, run01/table_measure/detail.png, run01/table_measure/regions.png, run01/view_clear/after.png, run01/view_clear/before.png, run01/view_clear/sweep/articulated-sweep-1792285680927845014.npz, run02/approach/after.png, run02/approach/before.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-10-18 (labowner): what (as this caller put it): Fresh foreground-flask cap/support measurement and coupled upright/flat microscope placement endpoint searches through native public pose prediction.
- 2026-10-18 (labowner): what (as this caller put it): Foreground upright flask to microscope, with operator permission for any grip provided the cap never points downward. Read-only route/axis search, empty approach and guarded recovery.
- 2026-10-18 (review, from a session): (camera_near_flask_microscope_preflight) superseded: An initial orientation screen retained 7 of 22 candidates, but the operator later corrected the imposed upward-cap requirement and explicitly allowed sideways carrying. Reuse joint grasp-and-placement planning, but not the superseded upright-only orientation filter. Use instead: Apply the operator's actual constraint: sideways is acceptable and the cap must not point directly downward..
