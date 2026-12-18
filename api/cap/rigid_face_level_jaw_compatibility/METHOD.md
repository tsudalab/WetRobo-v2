# rigid_face_level_jaw_compatibility

**Status: in_use**

Extend existing review_body_vertical with --compare-closing: combine two-view manually reviewed body directions with native tool geometry at the captured pose and existing face_plane.line_plane_angle. Report whether a rigid grasp can geometrically make its broad face level while maintaining a horizontal closing line. No added rejection or motion threshold.

## Setup

Current stationary multicamera snapshot, two physical in-plane edge directions reviewed in accepted cameras, runtime arm profile and captured q. Head RGB may aid identity but its refused metric transform is not used.

## Measured results

Real face87 estimated broad-face tilt70.17deg and closing-to-face46.11deg. The latter is invariant for a rigid grasp and the minimum possible face tilt under ideal horizontal closing. Three offline tests passed. Used to abandon ineffective pointing-only placement and physically set sample down for regrasp via92–96. Broad face and line hypotheses are coarse; no independent metric certification. Promoted737422f2 asshared35f20b7982de78e7e2cf53701cf7f2d8bbf7feef.

## Verdict

Check grasp compatibility before transporting a flask to a horizontal stage. If incompatible, regrasp a supported flask with the closing line in its broad-face plane; tool-axis alignment alone cannot fix the invariant.

Tried by labowner on 2026-11-07; last updated by labowner 2026-11-07.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 9 in `api/move/runtime_tool_reference_approach/code/`, 4259 in `api/move/reviewed_move_and_find_api/code/`, 3 in `api/cap/fitted_reviewed_move_and_capture/code/`, 1 in `api/move/reviewed_motion_import_orchestration/code/`, 4 in `api/move/reviewed-vertical-move/code/`, 1 in `api/cap/reviewed_payload_roll/code/`, 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 1 in `api/move/portable_fixture_approach_and_retreat/code/`, 88 in `api/move/measured_tool_angle_goal_api/code/`, 66 in `api/carry/deterministic_object_transfer_workflow/code/`, 239 in `api/cap/cap_rotation/code/`, 2 in `api/see/multiview_body_direction_review/code/`, 2 in `api/move/portable_fixture_entry/code/`, 1 in `api/cap/saved_mount_frame_triangulation/code/`.

## Update notes (from the weekly refresh)

- 2026-11-07 (review, from a session): (rigid_face_level_jaw_compatibility) in_use: Face87 measured 70.17° face tilt and 46.11° closing-line-to-plane angle, identifying an incompatible attachment. The diagnostic extension passed three tests and was promoted to shared35f20b7. Use before carrying a flask to a destination requiring both horizontal jaws and a particular body attitude; an incompatible rigid hold requires a changed grasp. Use instead: A compatible regrasp planned together with the destination attitude and connecting path..
