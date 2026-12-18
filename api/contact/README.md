# contact/ — finding contact and stopping on it

Come here to lower the gripper until it meets something, or to move near the table, the object or a fixture and
stop when the arm feels a load. Know this first: nothing here measures pressure at the fingertips. Every unit but
one stops on a change in joint torque ("load"), and none of them can tell by itself whether the table, the object
or nothing at all was touched; check a camera picture after each stop. The one exception, `touch-height`, watches
position instead - whether the fingertips still follow the command down - and is the one that has measured the
table (eleven touches within 0.8 mm, 2026-12-05); torque changed by 0.07 N m at those touches, less than at any
start or stop. The three skills (folders with a `SKILL.md`,
the instructions an agent follows) are the current way. The other folders are the code behind them or records
(`METHOD.md`) of single trials, several of them broken off before they finished.

Since 2026-12-06 the hub itself ends any move toward something when the arm presses firmly (the joint torques rise
more than free motion makes them, `hub/rt/firm_contact.py`): the arm backs off and the move returns `contact` with
kind `firm_rise`. A step that presses on purpose (seating a tube, turning a cap, shutting a lid) is made inside
`with arm.pressing():`.

## Start here

| you want to | use | how |
|---|---|---|
| measure a height (the table, a thing's or a cap's top) by touching it with the fingertips, to 0.25 mm | [`touch-height`](touch-height) | `touch_height.measure(arm, max_descent_m)`, then `height_between(table, top)` |
| lower the gripper until it touches something: go down a limited distance and stop on contact | [`contact_seek`](contact_seek) | read `SKILL.md`; `arm.plan_contact_descent(max_descent_m, camera)` then `arm.descend_until_contact(max_descent_m, camera)` |
| pick a light object off the table when touching the table is allowed, and stop if the arm load rises | [`tabletop_contact`](tabletop_contact) | read `SKILL.md`; put the move inside `with arm.tabletop_contact(phase) as load_guard:` |
| move close to the microscope or another big fixed object, or to the object being grasped, and keep going until load rises instead of stopping just for being near | [`reviewed-fixture-contact`](reviewed-fixture-contact) | `scripts/contact_policy.py` → `decide_contact_motion(review)` then `move_with_contact_monitor(arm, delta_m=..., tool_axis=..., review=..., phase=...)` |
| check afterwards, from saved logs, whether a stop looks like real contact; no robot needed | [`native_path_contact_audit`](native_path_contact_audit) | `code/analyze_run.py --hub-root HUB --report RUN_REPORT` |

## All units

| unit | in plain words | state |
|---|---|---|
| [`bounded_contact_search`](bounded_contact_search) | scripts and results of a trial that took small sideways steps and short descents with an empty open gripper to find where it touches a flask | interrupted; contact and grasp not confirmed |
| [`bounded_horizontal_depth_contact_search`](bounded_horizontal_depth_contact_search) | record of that same search: small position steps taken from camera depth, then a limited descent | interrupted; where it touched was not proven |
| [`bounded_signed_contact_seek`](bounded_signed_contact_seek) | lower the gripper a limited distance and stop when a joint load changes (`Arm.plan_contact_descent`, `Arm.descend_until_contact`); record with a code snapshot | in use; one supervised grasp and lift seen, touching the table never proven |
| [`closed_grip_support_arrival_timing_verification`](closed_grip_support_arrival_timing_verification) | compare when a held object was expected to reach its support with when the load actually rose | interrupted; the stage test was not completed |
| [`contact_seek`](contact_seek) | skill: lower the gripper until it meets something, stopping on a change in joint load. In the same folder: code and tests behind `contact_seek`, the code `Arm.descend_until_contact` runs since 2026-12-11 (was hub/contact_seek.py), the runner (`run.py`) and the offline check of saved runs (`analyze_run.py`) | in use (has `SKILL.md`); experimental, a stop is not proof of touch; in use (tests present); experimental, table touch and grasp unverified |
| [`contact_timing_verification`](contact_timing_verification) | scripts and data for the arrival-timing check (`contact_timing.py` → `evaluate_contact_timing`) | interrupted; the timing test was not completed |
| [`level_closing_signed_contact_descent`](level_closing_signed_contact_descent) | go down to contact while keeping the jaws level | record of a trial (2026-11-07); it runs, but what was touched near the stage stayed unresolved |
| [`native_path_contact_audit`](native_path_contact_audit) | look through saved move logs for signs of contact (load and how well joints followed commands), without the robot (`analyze_run.py`) | in use; shows possible contact only, not what was touched |
| [`reviewed-fixture-contact`](reviewed-fixture-contact) | skill: move close to a large fixed fixture or the object to grasp and keep going until load rises, instead of stopping for nearness | in use (has `SKILL.md` and tests); in the one trial the flask tipped and placement failed |
| [`reviewed_fixture_proximity_contact`](reviewed_fixture_proximity_contact) | bench record and code snapshot for `reviewed-fixture-contact` | in use; software tests only, the real placement failed |
| [`tabletop_contact`](tabletop_contact) | skill: allow touching the table and the target while taking a light object off the table, watching arm load to stop | in use (has `SKILL.md`); one verification, flask grasp not complete |
| [`touch-height`](touch-height) | skill: measure the height of what is under the fingertips by one slow descent, ended when the fingertips stop following the command; the height comes from the arm's joints, not from a camera | in use (has `SKILL.md`, tests, records); arm1 on the bare table 2026-12-05: sd 0.23 mm over eleven touches; a known height and the other arms not yet measured |
