# saved-mount-frame-triangulation

**Status: tried**

Extend existing cap/cap_rotation/triangulate_reviewed_point.py to read calibrate_mount_run saved RGB-D frames at an explicit frame index. Reuses existing accepted transforms and unchanged ray solver; no repeated motion, no calibration adoption.

## Setup

experiments/microscope_imaging_20261107/finger-measure17, tip17, cap17, observed-approach18, final-descent19, close20, empty-recovery21; source code extended in existing worktree entrypoint.

## Measured results

Nine hardware-free capture/triangulation tests passed. Real finger-measure17 closed-frame index4 read successfully; selected fingertip ray residual1.532mm and cap residual0.837mm. Native mount estimate30deg was not adopted. Selected fingertip was18.4mm behind model tip along robot x, but relative-point approach18/descent19 ended in empty close20 ratio0.0014. Recovery21 rose50mm and reopened0.99; image confirmed flask on table and no payload.

## Verdict

Saved-frame reader works on real recording; landmark identity and actual grasp geometry remain unqualified. Ray agreement does not certify 3D accuracy or contact. Do not repeat approach18/19 as a proven grasp.

Tried by labowner on 2026-11-07; last updated by labowner 2026-11-07.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 9 in `api/move/runtime_tool_reference_approach/code/`, 4259 in `api/move/reviewed_move_and_find_api/code/`, 5 in `api/cap/fitted_reviewed_move_and_capture/code/`, 1 in `api/move/reviewed_motion_import_orchestration/code/`, 4 in `api/move/reviewed-vertical-move/code/`, 1 in `api/cap/reviewed_payload_roll/code/`, 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 2 in `api/move/portable_fixture_approach_and_retreat/code/`, 88 in `api/move/measured_tool_angle_goal_api/code/`, 66 in `api/carry/deterministic_object_transfer_workflow/code/`, 239 in `api/cap/cap_rotation/code/`, 2 in `api/see/multiview_body_direction_review/code/`, 3 in `api/move/portable_fixture_entry/code/`.

## Update notes (from the weekly refresh)

- 2026-11-07 (review, from a session): (saved-mount-frame-triangulation) tried: Fingertip/cap ray residuals of 1.532/0.837 mm were followed by an empty closure at aperture ratio 0.0014; recovery images showed the flask still on the table. The extension had nine reported offline tests, with eleven passing tests reported in the broader reuse audit. Use for reviewed geometric correspondence, with independent physical pad identification and contact verification before grasping. Use instead: Correct the physical pad correspondence or obtain another measured grasp before repeating these targets..
