# paired-transfer-pointing-preview

**Status: tried**

Existing paired_reach.preview_transfer imports extracted level_destination.plan_level_destination to preview sequential public Cartesian plans with variable pointing. Runtime arm facts, caller source normal, actual FK jaw residual, nominal intermediate tilt and named fit/acceptance thresholds. Read-only; no motion authority.

## Measured results

2026-10-28 related planner/composition tests64 passed, skill valid. Fresh body186 multicamera snapshot: source flask foreground table, stage empty, parked empty arm; side/RS calibration pass1.12/0.64deg, head refused. body187 archived-source diagnostic with runtime model and previous fitted-axis seed remains unreachable: jaw error55.8397mm, target attitude error42.2515deg. No physical actuation, no lease, no imaging. Current arm unchanged q and open. Source normals now explicitly hypotheses rather than implicitly validated when supplied.

## Verdict

Correction removes contradictory source-preservation criterion for deliberate reorientation but does not resolve actual placement. A failed local candidate is not proof all routes are unreachable. No physical successful replay; do not promote. Need visible opposing contact and measured broad-face supported/illuminated placement route before physical cycle.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): Commit379349dd1;16 robot-free tests. Read-only102 small-flask45-degree candidate final tilt0.418deg but intermediate20.595deg; vertical candidate jawmiss13.231mm rejected. Alternate broad-face-supported flask104 cap rayresidual0.710mm;106 source60deg/yaw90 candidate allpoints valid, maximum sampled tilt7.222deg, maximum jawerror3.653mm, finaltilt2.855deg. Actual empty approach108 to40mm modeled hover residual1.14mm/axis0.8deg but took63.043s and images show cap displacement/possible finger rim c
- 2026-10-24 (labowner, verdict): Useful to reject grasps that cannot reach destination or preserve orientation; numerical source/route predictions remain hypotheses. Actual approach discrepancy requires cleared remeasurement and per-finger review. No physical transfer or10second cycle validated; no promotion.
- 2026-10-28 (labowner, results): Commit c982b4263; 21 robot-free paired/level tests passed. Lift147 current-pose preview predicted80mm upward model-jaw motion, valid public plan and3.675deg nominal level-plane deviation. Actual lift149 via normal payload move stopped when aperture changed0.4929 to0.0014; actual images show flask slipped to table. Predicted rigid-plane behavior did not prove attachment. No promotion.
- 2026-10-28 (labowner, verdict): Current-pose preview works as a hypothesis generator only. Verify full object attachment during carry; aperture guard correctly stopped lost grasp. Improve contact before another payload transfer; do not replay147 from the changed state.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 2 in `api/carry/reviewed_supported_partial_release/code/`, 6 in `api/grasp/observed_finger_target_depth_alignment/code/`, 169 in `api/move/operator_qualified_flask_gripper_roll_20261017/code/`, 2 in `api/microscope/single_view_stage_support_release/code/`, 2 in `api/microscope/reviewed_payload_pointing_carry/code/`, 39 in `api/grasp/top_down_body_visual_alignment_20261017/code/`, 1 in `api/microscope/camera_near_flask_cap_lift/code/`, 7 in `api/contact/bounded_horizontal_depth_contact_search/code/`, 2 in `api/microscope/microscope_stack_roll_capability_check/code/`, 6 in `api/contact/closed_grip_support_arrival_timing_verification/code/`, 1 in `api/microscope/operator_confirmed_fixture_release/code/`, 4 in `api/microscope/microscope_flask_stack_preflight/code/`, 113 in `api/microscope/side_only_microscope_flask_stack_20261017/code/`, 14 in `api/models/molmo2_er/code/`, 139 in `api/grasp/side_only_body_contact_grasp_20261017/code/`, 113 in `api/grasp/one_sided_contact_review_20261017/code/`, 5 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (labowner): what (as this caller put it): Existing paired_reach.preview_transfer imports level_destination.plan_level_destination; preview_current_transfer now seeds from measured runtime pose/tool geometry and caller-relative jaw offsets. Read-only, no historic grasp-pose replay.
- 2026-10-24 (review, from a session): (paired-transfer-pointing-preview) tried: A hypothetical route predicted maximum plane tilt 7.222° and jaw error 3.653 mm. Subsequent physical approaches displaced the flask, including a pregrasp with 11.79 mm residual and 4.1° axis error; no grasp or supported transfer followed that preview. Commit 379349dd1 passed 16 planner tests. Use to screen numerical reachability, then refresh object geometry and verify actual pad contact; route feasibility does not prove support or attachment.
- 2026-10-28 (labowner): what (as this caller put it): Existing paired_reach/level_destination read-only transfer preview. Corrected explicit target-normal evaluation to compare terminal FK attitude with requested normal while retaining sampled source deviations and target errors; preserve mode retains existing whole-path criterion.
- 2026-10-28 (review, from a session): (paired-transfer-pointing-preview) tried: The evaluator fix passed 64 tests in commit c1da5110. Re-evaluating archived body150 with the current model produced 55.84 mm jaw error and 42.25° terminal attitude error, rejecting that candidate without proving global infeasibility; intermediate clearance remained unverified. Use for correctly scoped candidate evaluation, followed by separate path-clearance and physical checks.
