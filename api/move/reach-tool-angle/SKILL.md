---
name: reach-tool-angle
description: Reach a signed relative gripper roll angle through measured feedback with Arm.roll_tool_by, and interpret reached or interrupted receipts. Use for angle-goal commands; not general pointing changes or proof of cap rotation.
---

## Hindsight — 2026-12-10 loaded pouring stroke dropped the bottle

In `carry/right-bottle-from-reviewed-cap/pour_20261210/roll31`, arm3's public
continuous roll achieved 109.298 degrees of wrist travel, but its side-held
medium bottle dropped into the tray and the gripper read essentially empty.
This is failed payload transport, not a measured bottle tilt. Earlier empty-hand
or supported-cap rotation results do not qualify a suspended bottle grasp.
When bottle orientation ceases to follow the hand, use supported upright
regrasping before another loaded stroke; merely returning upright while suspended
does not reseat the cap. Increasing squeeze had not prevented this drop.
Use fixed views to measure the bottle and wrist images to inspect the pads.
No new motion limit or loaded-roll default was introduced from this failure.

For a maximum signed stroke, use `arm.roll_tool_max(direction, camera=...,
angle_limit_deg=reviewed_ceiling, ...)`. `arm.maximum_tool_roll(...)` previews the
current selection without motion. It selects command travel within runtime bounds,
not a measured mechanical limit. Do not enable an excluded actuator through this
API. Its normal qualification requirements still apply.

For speed trials, `segment_duration_s=1` shortens command intervals; it does not
promise continuous movement or one-second total execution. An explicit
`tolerance_deg=1, endpoint_review=...` can avoid tiny endpoint backoffs when the
task accepts that residual. Native limits and guards are unchanged. Use the
receipt's measured total and component times, and inspect actual attachment.
See `move/fast_tool_roll/README.md` for implementation and physical evidence.

For an uninterrupted bounded stroke, use the new
`arm.roll_tool_continuous(angle_deg, camera=..., duration_s=5)`.
Read [continuous rotation](references/continuous-rotation.md) for the executor
dependency, measured timing, directional limitation, and the combined
capture/review/rotate/capture API. This has real empty-hand 45-degree evidence in
both directions; continuous 360 degrees or loaded cap rotation is not established.
Read the current registry: arm1 joint 6 was explicitly enabled on 2026-10-23.
Enabled roll and qualified wrist homing are separate: the runtime
`pose_preserve_joints` setting retains the wrist during fixed-pose moves.

Use `arm.roll_tool_by(angle_deg, camera=..., timeout_s=...)` for one relative
angular goal, analogous to a displacement command. The API fixes the endpoint
from the initial measured state and corrects normal underreach internally.
Positive means right-hand rotation about mounted tool z. Angles are unwrapped:
360 degrees requires a full measured revolution, not the same final orientation.

Read runtime driven joints, command limits and current capability evidence. A
normal-control exclusion is not physical locking, but this API does not enable
excluded joints. It requires an owned lease and validates the full rotational
sweep. Keep the workspace's calibration and object/contact review prerequisites.
There is no need for a special calibration prompt from the operator.

```python
from hub.tool_roll import ToolRollRefused

try:
    result = arm.roll_tool_by(30, camera="side", timeout_s=120)
except ToolRollRefused as exc:
    result = exc.report
# Inspect result['reached'], ['achieved_angle_deg'], ['remaining_angle_deg'].
```

Ordinary underreach is handled inside the call. Do not retry a thrown exception
automatically: inspect its receipt and current scene. The API holds after an
attempted movement and rechecks the endpoint; hold/measurement failures are
explicit. A reached tool angle does not establish that a held cap did not slip.

`segment_duration_s` times each internal segment. `timeout_s` prevents another
segment after its budget expires; an active guarded segment may finish later.
Neither parameter requests a continuous five-second revolution. The existing
segment, torque, tracking, workspace and lease guards remain active.

### Task precision and small loaded settling

`precision_policy` optionally supplies `held_joint_rad`, `jaw_position_m`,
`full_orientation_deg`, and a concrete `review`. Defaults remain0.003rad,
2mm and0.5degrees. A reviewed trial may allow at most2degrees,8mm and2degrees.
The wider explicit ceiling follows a2026-10-22 loaded trial: about1.3degrees
held-joint settling with retained opposing cap contact and normal native loads.
This is an opt-in task acceptance criterion, not a native guard relaxation.
These are task pose-precision checks; exceeding them is not evidence of overload
and does not require releasing or retreating. The API holds on an interrupted
goal. Inspect current grasp and cumulative drift before continuing or correcting.
Native torque/tracking/workspace/lease stops remain distinct and are never retried
by this policy. Angle endpoint tolerance is separate: default0.5degrees, or an
explicitly reviewed task criterion up to1degree as described above.

Drift is measured against the original call pose, never a reset baseline at each
segment. Before continuing with held-joint drift beyond the default0.003rad, the
API checks a fresh sweep from actual feedback to the remaining commands. Commands
continue to request the original held pose. It waits for measured settling after
each stream before assessing response, avoiding a stale endpoint during planning.
Offline tests cover bounded drift, cumulative growth, fresh-path refusal and
unchanged behavior on native guard faults. Physical full loaded goals remain to
be established; a small partial response is not a reached angle.

Fast start elsewhere: verify runtime capability and full requested travel, review
the scene and grasp if loaded, call once, then review its receipt and actual image.
No bench coordinates are used. Clean end-to-end replay time is not yet measured.

Evidence: `move/angle_target_api/README.md` documents the API and its
64 mocked tests on 2026-10-20. These establish software behavior only; a continuous
full turn and loaded cap rotation are not physically validated.

## Physical empty-hand verification, 2026-10-21

`move/angle_target_api/run_20261021/goal30/report.json` records one
`roll_tool_by(30, camera='head', segment_duration_s=3, timeout_s=120)` call:
measured +29.936999 degrees, remaining +0.063001 degrees, reached=true,
post-hold settled=true, four internal segments, no failed criteria and no separate
endpoint-correction pass. The receipt reports 45.593 seconds. The other five
joint readings and gripper opening were unchanged. Fresh head and RealSense
images in `goal_before/` and `goal_after/` visually confirm empty gripper rotation;
the precise angle is encoder-derived, not independently measured from the images.

Joint 6 remained excluded from normal control. The existing operator-authorized
temporary qualification wrapper was used and restored the profile after each
attempt. A preceding +0.05 rad trial measured +0.044314 rad. This does not establish
permanent enablement, repeatability across poses, loaded rotation or full travel.
Use `microscope/microscope_stack/qualified_roll.py --goal-api` only within its
existing qualification requirements; never treat this result as permission to
register a different robot's actuator or copy this run's angles/coordinates.

All three registered cameras passed native table-normal checks. RealSense first
misidentified the microscope as the gripper; a reviewed native label corrected
that match, but a second preflight still saw a 15 mm point near the tool edge.
That depth discrepancy remains unresolved. Side appearance matching also included
the microscope despite a tight relabel, so its cloud was not used for this trial.
Head had a reviewed correct mask and visually separated tool/fixtures; the small
qualification sweep measured >=182 mm clearance there. No camera transform,
geometry margin, native actuator guard or home-pose waiver was changed/used.
Select a suitable calibrated view and review self masks at runtime; do not
automatically switch cameras merely because one refuses a path.
# Site collision opt-out, 2026-10-23

`site-policy-roll.patch` and `continuous-site-policy.patch` integrate the hub's
explicit collision opt-out with both angular APIs. Skipped checks retain null
image time and clearance (not an invented frame or infinite measured distance).
The angular executor skips only collision-frame age when the current site still
has collision checking disabled. Re-enabling it invalidates a skipped receipt.
Five focused tests cover this policy, strict JSON receipts and missing timestamps.
All actual actuator, tracking, workspace, lease and held-pose checks remain.
