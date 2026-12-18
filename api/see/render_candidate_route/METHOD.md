# render_candidate_route

**Status: tried**

Render saved nominal articulated jaw-center trajectory and moving gripper model over the original camera image; separately mark an unvalidated next approach leg.

## Measured results

Run13/front_turn_preview passed native and articulated checks, modeled minimum24.22 mm, no robot command. Created PNG and animated GIF in route_view2 and analysis page. Cyan is model trajectory/tool; dashed amber is unvalidated cap approach. Visual review of animation reveals apparent start-pose model/finger correspondence mismatch requiring diagnosis before dispatch. No calibration or geometry change.

## Verdict

User-visible planned-route evidence, not executed motion or independent collision proof. Preserve background and label predicted quantities and unchecked leg explicitly.

Tried by labowner on 2026-10-19; last updated by labowner 2026-10-19.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/camera_near_flask/empty_withdrawal_method`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/carry/cap_supported_broad_face_placement/code/`, 2 in `api/move/empty_tool_withdrawal_union_cloud/code/`.
