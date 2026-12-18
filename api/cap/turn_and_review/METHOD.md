# turn_and_review

**Status: in_use**

Runs a supported cap turn and captures three-view outcome evidence in one call, returning stage verdicts, measured rotation, stop reasons and image links.

Tried by review, from labowner on 2026-10-24; last updated by review, from labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`; left behind: recovery09/after_forward_views/head/frame.npz, recovery09/after_forward_views/head/raw.png, recovery09/after_forward_views/head-raw.png, recovery09/after_forward_views/realsense/frame.npz, recovery09/after_forward_views/realsense/raw.png, recovery09/after_forward_views/realsense-raw.png, recovery09/after_forward_views/side/frame.npz, recovery09/after_forward_views/side/raw.png, recovery09/after_forward_views/side-raw.png, recovery09/after_forward_views/snapshot-1792631222348973124-head.png, recovery09/after_forward_views/snapshot-1792631222348973124-realsense.png, recovery09/after_forward_views/snapshot-1792631222348973124-side.png, recovery09/after_forward_views/snapshot.png, recovery09/after_negative_views/head/frame.npz, recovery09/after_negative_views/head/raw.png, recovery09/after_negative_views/head-raw.png, recovery09/after_negative_views/realsense/frame.npz, recovery09/after_negative_views/realsense/raw.png, recovery09/after_negative_views/realsense-raw.png, recovery09/after_negative_views/side/frame.npz).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 4264 in `api/move/reviewed_move_and_find_api/code/`, 3 in `api/cap/fitted_reviewed_move_and_capture/code/`, 3 in `api/move/reviewed_motion_import_orchestration/code/`, 1 in `api/move/reviewed-vertical-move/code/`, 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 88 in `api/move/measured_tool_angle_goal_api/code/`, 66 in `api/carry/deterministic_object_transfer_workflow/code/`, 239 in `api/cap/cap_rotation/code/`.

## Update notes (from the weekly refresh)

- 2026-10-30 (review, from a session): (turn_and_review) tried: One session reported a roughly 0.9° correction and return; another reported a 25° turn away and back with visible bottle-body following. A third preserved the already-facing orientation and explicitly reported that no bottle rotation occurred and the physical demonstration remained incomplete. Use fresh body-label evidence to distinguish an executed round trip from an unchanged bottle that already satisfies the final orientation.
