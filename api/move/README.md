# move/ — moving the arm: pointing down, wrist angle, paths, vertical moves, entering and leaving fixtures, retreats

Come here to move the arm itself: point the gripper down, go straight up or down, turn the wrist, follow a path
through several points, go into the microscope or another fixture and come back out, or back away when the gripper
is stuck close to something. The same capability often sits in two or three folders: a skill (a folder with a
`SKILL.md`, the instructions an agent follows), the code and tests it was built from, and a record (`METHOD.md`:
what was tried on the bench and how it ended). Start from the rows below; the records say how far each was proven
on the real robot. Almost every call is a method of `Arm` in `hub/motion.py`; each needs your own lease (your turn
on the arm) and leaves the hub's safety stops on. In unit names, "reviewed" means someone looked at the camera
pictures before and after the move, and "empty" means the gripper holds nothing. Turning the wrist works only on
an arm whose joint 6 is switched on in the registry.

## Start here

| you want to | use | how |
|---|---|---|
| whether an arm reaches a point from straight above (which arm grips the cap, where the holder holds it) | [`top-down-reach`](top-down-reach) | `top_down_reach.where(arm, grip_point_m)`, out of reach `hold_point(...)`; model only |
| point the gripper (hand, tool) straight down, or move to a position while it points down, to come at something from above | [`point-tool-down`](point-tool-down) | read `SKILL.md`; `arm.point_down()` or `arm.move_to_down(xyz)` (`hub/motion.py` → `Arm`) |
| move the arm straight down or straight up by a distance: lower it, raise it, lift it, with a check before and pictures after | [`reviewed-vertical-move`](reviewed-vertical-move) | read `SKILL.md`; `api/cap/cap_rotation/reviewed_vertical_move.py` → `reviewed_vertical_move(session, distance_m=..., scene_review=...)` |
| turn the wrist: rotate (roll) the gripper by an angle, as far as allowed, or in one smooth stroke | [`reach-tool-angle`](reach-tool-angle) | read `SKILL.md`; `arm.roll_tool_by(angle_deg, camera=..., timeout_s=...)` |
| move the hand through several points along a path (waypoints, a route, a straight line) | [`native_cartesian_path_capture`](native_cartesian_path_capture) | read `METHOD.md`; `Arm.plan_path(waypoints_m)` then `Arm.move_path(waypoints_m, duration_s=...)` |
| go into a fixture such as the microscope stage and come back out: approach, enter, leave, withdraw | [`reviewed-vertical-move`](reviewed-vertical-move) | read `references/portability.md`; `approach_fixture(...)` and `retreat_fixture(...)` in `api/cap/cap_rotation/reviewed_vertical_move.py` |
| go back to a place in a fixture that worked before (return to a saved position) | [`reach-reviewed-fixture-pose`](reach-reviewed-fixture-pose) | `scripts/reach_reference.py` → `register_fixture_success(...)` then `reach_cached_fixture(...)` |
| back the empty gripper up and away when it is already too close to something: retreat, escape, pull out | [`review_empty_upward_retreat`](review_empty_upward_retreat) | read `SKILL.md`; `api/calibrate/position_calibration/move_capture.py --review-empty-upward-retreat` |
| get moving again when a joint ended past its limit and every move is refused: bring the joints back inside their limits | [`arm_recover_joint_bounds`](arm_recover_joint_bounds) | read `METHOD.md`; `Arm.recover_joint_bounds()` |
| come back the way you went, go the same way to a fixed instrument, or repeat what a person showed by hand (retrace; kept or hand-taught routes) | [`routes`](routes) | `routes.mark`, `routes.back`; kept: `routes.save_trip`, `routes.play`, `routes.play_taught` |

## All units

| unit | in plain words | state |
|---|---|---|
| [`angle_target_api`](angle_target_api) | code and tests for turning the wrist by a set angle in one call (`Arm.roll_tool_by`); the skill for it is `reach-tool-angle` | in use (tests present); a full turn is not established |
| [`arm_back_inside`](arm_back_inside) | bring the arm back inside the allowed work space after it ended slightly outside while holding an object (`Arm.back_inside`); no code | record of a trial (2026-10-24); worked for that one case |
| [`arm_recover_joint_bounds`](arm_recover_joint_bounds) | bring the joints back inside their limits when the arm settled past a limit and normal moves are refused (`Arm.recover_joint_bounds`); no code | in use; a later try failed with the joint not responding (2026-10-24) |
| [`cartesian_path`](cartesian_path) | code and tests for moving the hand through a list of points along a path (`Arm.plan_path`, `Arm.move_path`) | in use (tests present); carrying an object along a path not verified |
| [`continuous_tool_roll_20261023`](continuous_tool_roll_20261023) | turn the wrist in one smooth stroke without stops in between (`Arm.roll_tool_continuous`), with pictures before and after | in use; empty-hand strokes done both ways, full turn and turning while holding not proven |
| [`empty_jaw_relief`](empty_jaw_relief) | skill: when the empty open gripper ends just past a joint limit, find a small change of pointing that brings it back inside, then make that move. In the same folder: the planning script (`plan.py`) and bench record for `empty_jaw_relief` | in use (has `SKILL.md`); empty gripper only; in use; a tilted candidate improved pointing down without ending on the joint limit |
| [`empty_public_tool_axis_withdrawal`](empty_public_tool_axis_withdrawal) | pull the empty gripper back along its own axis, away from the microscope | interrupted; failed, touched and shifted the microscope, do not replay |
| [`empty_tool_withdrawal_union_cloud`](empty_tool_withdrawal_union_cloud) | search for a clear way to pull the empty gripper back, checked against all depth pictures together, then one retreat | record of a trial (2026-10-19); one empty retreat verified |
| [`fast_tool_roll`](fast_tool_roll) | code and tests for turning the wrist as far as allowed in one direction, with timing options (`Arm.roll_tool_max`, `Arm.maximum_tool_roll`) | in use (tests present); not continuous rotation, physical end stops not measured |
| [`guarded_tool_roll`](guarded_tool_roll) | turn the gripper about its own axis with checks and small corrections (`Arm.plan_tool_roll`, `Arm.roll_tool`), and line it up while held above the target | in use; only where joint 6 is driven; cause of the stall in the positive direction unresolved |
| [`joint6_continuous`](joint6_continuous) | bench trials of the wrist joint (joint 6) turning smoothly, with the evidence; its scripts call `reach-tool-angle` | record of a trial (2026-10-23); 45 degree strokes reached both ways, full turn not verified |
| [`level_jaw_api`](level_jaw_api) | code, tests and many trial files for moving along a path while keeping the jaws level (`Arm.move_path(..., level_closing=...)`) | record of a trial (2026-10-28); experimental, no grasp occurred |
| [`maximum_tool_roll_goal`](maximum_tool_roll_goal) | turn the wrist to the largest allowed angle in one direction, used in cap turning and in resetting the empty hand | in use; does not show the physical end of travel, fast continuous rotation not implemented |
| [`measured_angular_goal_rotation`](measured_angular_goal_rotation) | short note: turn to a set angle using measured feedback (`Arm.roll_tool_by`); no code | in use; no verdict recorded |
| [`measured_tool_angle_goal_api`](measured_tool_angle_goal_api) | turn the wrist by a set angle in one call, making up any shortfall from measured feedback (`Arm.roll_tool_by`) | in use; small empty-hand turn verified once, turning while holding not verified |
| [`move_with_the_gripper_pointing_downward`](move_with_the_gripper_pointing_downward) | short note: move to a position with the gripper pointing down (`Arm.move_to_down`); no code | in use; no verdict recorded |
| [`native_cartesian_path_capture`](native_cartesian_path_capture) | move the hand through several points along a path, then take camera pictures (`Arm.plan_path`, `Arm.move_path`) | in use; empty move verified, carrying an object not verified |
| [`operator_qualified_flask_gripper_roll_20261017`](operator_qualified_flask_gripper_roll_20261017) | trial of turning the gripper so the fingers fit a flask, then grasp, lift and return | interrupted; grasp, lift and return worked, the stacking task was not finished |
| [`point_the_gripper_downward`](point_the_gripper_downward) | short note: turn the gripper to point down where it is (`Arm.point_down`); no code | in use; no verdict recorded |
| [`point-tool-down`](point-tool-down) | skill: point the gripper straight down, or move to a position with it pointing down (`arm.point_down()`, `arm.move_to_down(xyz)`, `arm.down_axis()`) | in use (has `SKILL.md`); does not choose the wrist angle or certify a grasp |
| [`portable_fixture_approach_and_retreat`](portable_fixture_approach_and_retreat) | go into a fixture and come back out with one call each (`approach_fixture`, `retreat_fixture`), written to work on other robots too | in use; the new combined execution is not yet tried on the robot |
| [`portable_fixture_entry`](portable_fixture_entry) | the same fixture entry and exit calls, tested offline and in read-only live runs | record of a trial (2026-10-29); software only, not qualified on the robot |
| [`public_downward_tool_api`](public_downward_tool_api) | record and code snapshot of adding `Arm.down_axis()`, `Arm.point_down()` and `Arm.move_to_down(xyz)` to the shared hub | in use; software checks only, not a grasp certification |
| [`public_level_closing_path`](public_level_closing_path) | move along a path while keeping the closing line of the jaws level | record of a trial (2026-10-28); experimental, one empty retreat and one empty approach stopping short of the target done |
| [`reach-reviewed-fixture-pose`](reach-reviewed-fixture-pose) | skill: save a fixture approach that worked, then return to it in one move if the scene still looks the same | in use (has `SKILL.md` and tests); does not certify clearance while carrying, or placement |
| [`reach-tool-angle`](reach-tool-angle) | skill: turn the wrist (roll the gripper) by an angle, as far as allowed, or in one smooth stroke | in use (has `SKILL.md` and tests); full turn and turning while holding not established |
| [`reviewed_fixture_reference_fast_return`](reviewed_fixture_reference_fast_return) | record of adding the quick return to a saved fixture position (snapshot of `reach-reviewed-fixture-pose`) | record of a trial (2026-10-29); planning worked live, the return move itself was not executed |
| [`reviewed_model_plane_fixture_entry`](reviewed_model_plane_fixture_entry) | measure the centre and height of a flat part of a fixture, then enter it with the empty gripper and come out | in use; worked with the empty gripper at the microscope stage (enter and withdraw), not tried while carrying |
| [`reviewed_motion_import_orchestration`](reviewed_motion_import_orchestration) | rework of the vertical-move script so taking pictures, planning and moving run in one process | record of a trial (2026-10-24); use `--observe-only` to capture then measure |
| [`reviewed_move_and_find_api`](reviewed_move_and_find_api) | one call that makes the checked move and then searches the API list (`reviewed_move_and_find_api`) | in use; verified as a read-only combination |
| [`reviewed-vertical-move`](reviewed-vertical-move) | skill: move straight up or down by a distance, enter or leave a fixture, with checks before and camera pictures after | in use (has `SKILL.md`); empty moves demonstrated, placement not verified |
| [`review_empty_upward_retreat`](review_empty_upward_retreat) | skill: lift an empty open gripper up and away when it is already closer to something than planning normally allows. In the same folder: bench record and code snapshot for `review_empty_upward_retreat` | in use (has `SKILL.md` and tests); empty gripper only; record of a trial (2026-10-18); recovery only, not for approach or carrying |
| [`routes`](routes) | mark a pose and come back along the path the arm really took; keep named routes to an instrument that stays put and replay them as taught; teach a route by hand with the motors off and play it back, gripper included (was hub/routes.py until 2026-12-11) | in use (has `SKILL.md` and tests); arm2's focus-knob route taught by hand and played 2026-12-15 |
| [`runtime_tool_reference_approach`](runtime_tool_reference_approach) | approach using the current jaw or fingertip position as the reference point | interrupted; moved the microscope, do not retry |
| [`tool_down_api`](tool_down_api) | installer, tests and a copy of the `point-tool-down` skill for the pointing-down calls | in use (has `SKILL.md` and tests) |
| [`top-down-reach`](top-down-reach) | The ring around an arm's base in which its fingertips, pointing straight down, reach a given height above the table: as numbers, as an answer for one point (inside, or how far to move the thing), and drawn on the cameras' pictures. | in use (has `SKILL.md`, tests); tabulated from the planner 2026-12-05, not yet checked against moves |
