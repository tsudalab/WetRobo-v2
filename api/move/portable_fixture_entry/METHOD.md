# portable_fixture_entry

**Status: tried**

Existing reviewed_vertical_move.approach_fixture / retreat_fixture compose runtime hardware capabilities, current multiview selection and same-exposure correction, model-plane centre measurement, accepted-camera reprojection, whole-tool height descriptions and native approach/withdrawal. New helper imports existing APIs rather than another planner; supports injected reasoner/backend/geometry provider.

## Setup

Workspace commit e9888806. move/reviewed-vertical-move/references/portability.md documents robot-independent interface and hardware boundary. No arm lease or motion in this portability task. Current Piper with unaccepted head RGB-only; accepted side/Realsense.

## Measured results

163 offline tests passed in 1.18 s, including synthetic 5/6/7-joint settings, rotated gravity, custom meshes, native jaw offsets, same-frame correction, native missing capabilities and failure receipts. Real read-only runs: live_observe 87.6 s exposed underside misidentification; annotated same-frame correction ran in live_observe_reviewed; live_portable_plan 139.3 s reached native planning and preserved plan_unavailable; live_final_observe 137.5 s rejected a lateral-only centre after reprojection exposed model-plane rays at 1.03/2.13 m versus observed centre depth 1.13 m. found:false correction receipt bug fixed and regression-tested. Real captures retained in microscope/microscope_free_space/portability01.

## Verdict

Portable software composition and recorded evidence available. Automatic localization can remain unresolved in grazing/occluded views. New high-level execute/retreat and other robots NOT physically qualified; no promotion claimed for those branches. Existing lower-layer Piper stage entry remains the prior physical baseline. SO101 native adapter still lacks path and tool-geometry interfaces.

Tried by labowner on 2026-10-29; last updated by labowner 2026-10-29.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 9 in `api/move/runtime_tool_reference_approach/code/`, 4260 in `api/move/reviewed_move_and_find_api/code/`, 5 in `api/cap/fitted_reviewed_move_and_capture/code/`, 1 in `api/move/reviewed_motion_import_orchestration/code/`, 4 in `api/move/reviewed-vertical-move/code/`, 1 in `api/cap/reviewed_payload_roll/code/`, 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 88 in `api/move/measured_tool_angle_goal_api/code/`, 66 in `api/carry/deterministic_object_transfer_workflow/code/`, 239 in `api/cap/cap_rotation/code/`, 2 in `api/see/multiview_body_direction_review/code/`.

## Update notes (from the weekly refresh)

- 2026-10-29 (review, from a session): (portable_fixture_entry) tried: 163 tests passed and a 29-file package passed 35 tests after installation into an empty directory; no robot motion occurred. Real-image review rejected inconsistent boundary-ray geometry, and the final code returned needs_selection_review. Planning from the stored posture returned native plan_unavailable. SO-101 lacked native plan_path/move_path and jaw/mount implementations. Use as a tested software interface and portability starting point; new execution branches and other robot implementations still require physical qualification. Use instead: Use the previously image-verified empty-f
