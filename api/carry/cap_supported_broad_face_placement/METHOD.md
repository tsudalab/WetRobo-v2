# cap_supported_broad_face_placement

**Status: interrupted**

Public Cartesian preparation to grasp a supported upright flask by its cap and lay its broad face on microscope stage; broad-face normal checked separately from longitudinal tilt.

## Setup

Read workspace protocol, calibration prerequisite and grasp/carry/contact skills. Source run11; accepted side calibration. Runtime geometry only. Entry microscope/camera_near_flask/lay_flat_method/README.md.

## Measured results

run14/contact_align1 and body_approach1 completed. The open gripper tipped the flask before closure. Operator reports it fell behind the microscope; earlier stage-support claim was incorrect. No grasp, supported placement or successful transfer verified. clear_view1 executed; clear_more_preview was preview only and not dispatched. Recovery ended on operator steering to share contact policy.

## Verdict

Placement failed, not a certified method. Preserve successful load-monitored approach API separately as reviewed_fixture_proximity_contact, with policy #198 and verification correction #199.

## Earlier results and verdicts

- 2026-10-19 (labowner, results): Empty true-up retreat ~36 mm, empty horizontal withdrawal ~36 mm, open to 0.9914, cap-standoff approach completed through passing native/articulated checks. Cap depth and support silhouette reconstruction agree about 4 mm. Approach settled joint 5 -1.215848684 rad vs runtime lower -1.2; excess 0.90806 deg. Fresh cap IK candidates all rejected joint_limit. No closure/lift/flat support/release. Current wrist occludes target. See run11/outcome.json and joint_bounds.json.
- 2026-10-19 (labowner, verdict): Requires approved guarded recovery from measured out-of-bounds joint before further manipulation; no limit changes or direct joint dispatch. Flat endpoint hypotheses do not certify broad-face footprint or contact.
- 2026-10-19 (labowner, results): run12 fresh state unchanged: joint 5 -1.215848684 rad, runtime lower -1.2, excess .90806 deg. Side calibration registered, both physical checks pass. Morning-reference fixture audit rejected patch shifts [4,1] and [7,0] px; no blind Cartesian replay. No motion commanded this turn. Current gripper open .9914, no grasp. Evidence microscope/camera_near_flask/run12/outcome.json.
- 2026-10-19 (labowner, verdict): Preserve new straight approach instruction. Approved guarded joint-bound recovery remains required; then remeasure current fixture/target and plan from morning direction. Do not resume the superseded oblique cap-standoff approach or weaken checks.
- 2026-10-19 (labowner, results): Fresh status 1792369070.7753747: stationary, gripper .9914, joint5 -1.21585 vs lower -1.2. Inspected hub Arm API and kit RightJointMotion recovery: existing recovery=True covers Cartesian workspace violations only, not joint bounds. No dedicated joint-bound recovery operation found. No motion or guard changes. Concrete handoff: microscope/camera_near_flask/run12/recovery_handoff.md.
- 2026-10-19 (labowner, verdict): Needs operator-supported physical recovery or reviewed hub joint-bound recovery capability. Do not bypass ordinary rejected preflight or use direct joint/RPC dispatch. Resume using operator-selected morning direction after fresh geometry and bounds checks.
- 2026-10-19 (labowner, results): User-requested Arm('arm1').recover_joint_bounds() executed with defaults and own lease. Returned recovered=True. Joint5 moved from -1.21585 toward -1.17 and settled at -1.19031 rad, inside [-1.2,1.2]. All measured joints verified inside runtime ranges; fresh side image reviewed, stationary, open gripper .9914. Evidence run12/recovery_result.json and recovered_joint_bounds.json. Placement remains uncompleted.
- 2026-10-19 (labowner, verdict): Previous missing-recovery and out-of-bounds blockers resolved. Continue from fresh measured state with morning approach direction; do not reuse superseded oblique cap approach or blind fixture coordinates.
- 2026-10-19 (labowner, results): Run13 completed 3 guarded empty moves with fresh images: withdrawal, intermediate turn, return to 50 mm behind/40 mm below morning reference. Last flange [0.3139,-0.1424,1.0461] m; q5=-1.15199 inside bounds; opening .9914. Flask visibly upright, cap/body clear. Cap depth median1.18115 m; tag11 now visible but its pose disagrees with depth and registered grasp not reused. Direct cap/body approaches refused for microscope-objective interference. Cap source 1 has 5 sampled broad-face-down endpoint 
- 2026-10-19 (labowner, verdict): Joint-bound blocker resolved and return achieved. Approach still being planned; source cap region and support plane measured anew. Keep cap from pointing straight down. Do not claim flat endpoint prediction is support proof.

Tried by labowner on 2026-10-19; last updated by labowner 2026-10-19.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/camera_near_flask/lay_flat_method`).

## Update notes (from the weekly refresh)

- 2026-10-19 (labowner): what (as this caller put it): Lay the standing flask broad face on microscope; operator now selects morning approach direction and straight reach to cap or body.
- 2026-10-19 (labowner): what (as this caller put it): Operator-requested joint-bound recovery before straight morning-direction approach to cap/body and broad-face placement.
- 2026-10-19 (labowner): what (as this caller put it): Morning-direction approach to cap/body for microscope broad-face placement; joint-bound recovery now resolved using newly available hub API.
- 2026-10-19 (labowner): what (as this caller put it): Recover bounds, return to operator-selected morning approach side, measure cap/body and stage, then search grasp and broad-face-down endpoints with public IK before guarded approach.
- 2026-10-19 (labowner): what (as this caller put it): Attempt to lay upright microscope flask on its broad face; operator changed preference to lower-body side contact/grasp.
