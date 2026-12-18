# runtime-tool-reference-approach

**Status: interrupted**

Extend existing cap/cap_rotation/reviewed_vertical_move.py::_measurement_delta with measurement_reference_tool jaw/tip; import public hub.clearance.jaw_point plus existing measure_scene.relative_point_delta. Runtime geometry and measured target provenance returned together; no new motion controller or limits. Commit f9cbd7fb.

## Measured results

840 black-finger depth returned background1.46–1.48m; no move.841 current-jaw preview final goal reachable but raised intermediate unavailable.842 direct preserved-rotation approach completed motion/capture7.4704s but visibly moved and rotated microscope; contact-load warning peaks joint1 1.737Nm,joint5 1.249Nm,position residual19.796mm,rotation error4.639deg. No closure. stop_arm and collision event1793086151; stationary three-camera stop snapshot1793086202844607905.122 relevant arm-free tests passed; physical approach failed.

## Verdict

Do not promote or retry as a successful approach. Current tool model avoids background depth but does not prove correct body correspondence or fixture clearance. Stop remains in force; physical hand/fixture/cable contact is partly hidden and operator has been asked to inspect. Ten-second complete transfers remain unverified.

Tried by labowner on 2026-10-27; last updated by labowner 2026-10-27.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 4260 in `api/move/reviewed_move_and_find_api/code/`, 6 in `api/cap/fitted_reviewed_move_and_capture/code/`, 1 in `api/move/reviewed_motion_import_orchestration/code/`, 4 in `api/move/reviewed-vertical-move/code/`, 1 in `api/cap/reviewed_payload_roll/code/`, 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 88 in `api/move/measured_tool_angle_goal_api/code/`, 66 in `api/carry/deterministic_object_transfer_workflow/code/`, 239 in `api/cap/cap_rotation/code/`, 2 in `api/see/multiview_body_direction_review/code/`.
