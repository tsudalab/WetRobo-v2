# reviewed-payload-roll

**Status: interrupted**

Entry cap/cap_rotation/reviewed_payload_roll.py: compose current reviewed hull/body-axis evidence, runtime tool/up axes, public roll planning and sampled hull support-gap preflight; import existing stages and capture actual post-action views. No lower API implementation copied.

## Measured results

Roll537180deg refused before dispatch by runtime wrist interval. Roll538170deg/4s reached2.150deg, native stream contact at joint6 torque5.4305Nm near q6=-0.9283; posthold q6=-0.9358. Whole flask remained held. Stalled event recorded1792854660.83.13 no-arm tests pass; latest code distinguishes native stopped_by_contact from ordinary angle underreach. Historical receipt unchanged.

## Verdict

Not successful payload rotation; do not promote this mode or repeat positive wrist plateau blindly. Prior continuous_tool_roll_20261023 records same plateau near-0.94rad. Task continued by fitted Cartesian pointing/carry and successful supported release547/retreat548.

## Earlier results and verdicts

- 2026-10-25 (labowner, results): Eight robot-free tests; 128 tests across five related modules passed. Actual roll299/300 previews predicted 5.083/5.495 mm minimum support gap, below named 10 mm bound; both refused before dispatch. No physical payload roll validated. Subsequent existing fixed-axis lift303 stopped after native gain ramp: joint 6 moved 0.05543 rad vs 0.005 rad start guard, and retry 0.03068 rad. Fresh status confirms stopped, same q and aperture 0.5243.
- 2026-10-25 (labowner, verdict): Experimental preflight only. Do not promote or claim loaded-roll success. Do not repeat motion startup after the measured gain-ramp fault; retain native guards. Support/release and 10-second transfer objective remain unverified.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-25.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`; left behind: recovery09/after_forward_views/head/frame.npz, recovery09/after_forward_views/head/raw.png, recovery09/after_forward_views/head-raw.png, recovery09/after_forward_views/realsense/frame.npz, recovery09/after_forward_views/realsense/raw.png, recovery09/after_forward_views/realsense-raw.png, recovery09/after_forward_views/side/frame.npz, recovery09/after_forward_views/side/raw.png, recovery09/after_forward_views/side-raw.png, recovery09/after_forward_views/snapshot-1792631222348973124-head.png, recovery09/after_forward_views/snapshot-1792631222348973124-realsense.png, recovery09/after_forward_views/snapshot-1792631222348973124-side.png, recovery09/after_forward_views/snapshot.png, recovery09/after_negative_views/head/frame.npz, recovery09/after_negative_views/head/raw.png, recovery09/after_negative_views/head-raw.png, recovery09/after_negative_views/realsense/frame.npz, recovery09/after_negative_views/realsense/raw.png, recovery09/after_negative_views/realsense-raw.png, recovery09/after_negative_views/side/frame.npz).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 4264 in `api/move/reviewed_move_and_find_api/code/`, 7 in `api/cap/fitted_reviewed_move_and_capture/code/`, 1 in `api/move/reviewed-vertical-move/code/`, 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 88 in `api/move/measured_tool_angle_goal_api/code/`, 66 in `api/carry/deterministic_object_transfer_workflow/code/`, 239 in `api/cap/cap_rotation/code/`, 1 in `api/move/reviewed_motion_import_orchestration/code/`.

## Update notes (from the weekly refresh)

- 2026-10-25 (labowner): what (as this caller put it): Existing cap/cap_rotation/reviewed_payload_roll.py now optionally delegates once to Arm.roll_tool_continuous(duration_s), preserving native contact/partial result and post-motion images. Reuse audit read reach-tool-angle, image-directed-payload-tilt, carry-reviewed-payload and align-grasp-direction; no copied controller.
- 2026-10-25 (review, from a session): (reviewed-payload-roll) rejected: 2.15 deg achieved of a 170 deg request; native contact stop at 5.431 Nm near q6 -0.93. Do not use positive loaded rolls on arm1; use the opposite direction, or reorient before the grasp. Use instead: measured_tool_angle_goal_api.
