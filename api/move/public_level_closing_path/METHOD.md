# public_level_closing_path

**Status: tried**

Extend shared hub.pointing.solve_position_axis and Arm.plan_path/move_path with runtime closing-line/vertical objective, variable pointing, held measured joints and jaw-point targets. Existing native streamer and move_reviewed capture used unchanged in principle; no parallel planner.

## Setup

move/level_jaw_api/hub.patch; tests in same directory. Baseline .py.txt are inert audit snapshots, never imported.

## Measured results

36 no-arm tests pass. Real empty80mm retreat377 measured samples max model tilt0.854deg final0.298deg. Standoff approach max1.769deg final0.281deg. Final cap approach warned on load, target error~31mm, microscope appears displaced. No closure. Empty upward35mm/withdraw80mm recovery succeeded visually, flask stays stage; max tilt4.651deg includes disturbed initial posture, final0.315deg. Side/RealSense cap triangulation ray residual4.445mm differs from depth by~62mm. Head calibration approval pending.

## Verdict

One empty retreat and standoff achieved; experimental shared path primitive, not certified continuous horizontal motion, grasp, removal or autonomous cycle.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/level_jaw_api`; left behind: cap_triangulation04/head/frame.npz, cap_triangulation04/head/raw.png, cap_triangulation04/head-raw.png, cap_triangulation04/measurement/realsense-raw.png, cap_triangulation04/measurement/realsense-review.png, cap_triangulation04/measurement/side-raw.png, cap_triangulation04/measurement/side-review.png, cap_triangulation04/realsense/frame.npz, cap_triangulation04/realsense/raw.png, cap_triangulation04/realsense-raw.png, cap_triangulation04/side/frame.npz, cap_triangulation04/side/raw.png, cap_triangulation04/side-raw.png, cap_triangulation04/snapshot-1793115766238609487-head.png, cap_triangulation04/snapshot-1793115766238609487-realsense.png, cap_triangulation04/snapshot-1793115766238609487-side.png, cap_triangulation04/snapshot.png, recovery03/rs_detail.png, recovery03/side_detail.png, recovery03/views/head/frame.npz).

## Update notes (from the weekly refresh)

- 2026-10-28 (review, from a session): (public_level_closing_path) tried: Reported 36 passing tests and pending promotion 20261028-labowner-582b5f. Hardware traces gave maximum model tilt of 0.854° on retreat01, 1.769° on standoff, and 2.926° on approach02; approach02 also had about 31 mm target error and a load warning. No loaded cycle was demonstrated. Use the shared level_closing implementation for further qualified trials; passing tests and empty-tool traces do not certify loaded transfers or zero tilt.
- 2026-10-28 (review, from a session): (public_level_closing_path) tried: An 80 mm empty-hand retreat had model-derived tilt at most 0.85° over 377 logged points and approximately 0.30° after stopping; a later approach reached at most 1.77° and approximately 0.28° after stopping. These are encoder/model estimates, not optical confirmation or grasp success. Use for reviewed empty-hand level motion; contact approaches and loaded transfers still require physical qualification.
- 2026-11-10 (review, from a session): (public_level_closing_path) tried: The corrected approach reported maximum model jaw tilt of 0.58° and the shallower move 0.54°, both without reported load faults; the corrected grasp nevertheless closed empty. Use for controlled approach attitude, with separate visual validation of pad identity, usable contact area and grasp outcome. Use instead: Review both pads against the target before accepting grasp readiness..
