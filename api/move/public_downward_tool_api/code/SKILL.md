---
name: point-tool-down
description: Use WetRobo's public API to point a gripper vertically downward or approach a measured flange target with that direction. Distinguish downward pointing from axial roll when aligning fingers for a top grasp.
---

# Point a tool down

Use the shared `hub.motion.Arm` methods:

```python
axis = arm.down_axis()                 # Read only; derives -normalized vertical.
result = arm.move_to_down(flange_goal)  # Robot-frame metres, NOT object/jaw position.
# Alternatively, at a reviewed clear pose:
result = arm.point_down()              # Current flange target; jaws sweep an arc.
```

These methods reuse `move_to` and its guards. `point_down` defaults to the same
4 mm flange tolerance as `point_tool`, with an optional `tolerance_m` override.
Read both `tool_axis_error_deg` and the Cartesian residual/`within_tolerance`;
returning a result does not establish that either task tolerance was met.
Missing or malformed `frame.vertical_m` refuses before state access or motion.

Follow the current workspace lease, calibration and path-check protocol.
Inspect the full change of tool orientation at a clear hover before descent.
The API does not certify collision clearance, execute a grasp, or automatically
lift away from nearby objects. Compute the flange goal using the runtime tool
geometry at the desired orientation; do not substitute an object centroid.

## Finger opening direction

Downward pointing does not choose the axial roll. Use existing
`arm.plan_tool_roll(angle_deg, camera)` and `arm.roll_tool(angle_deg, camera)`
when the runtime profile supports them. These retain the jaw position and
check the rotating tool. Do not automatically enable joint 6 or change limits.
The stock firstbench profile currently excludes joint 6; earlier temporarily
qualified experiments do not make roll available in every ordinary session.

Labowner identified the run05 failure as fingers striking the flask body in the
near-grasp photo. At a clear hover, inspect the opening direction relative to
the body and plan a roll that puts fingers on opposite sides. Reobserve the
flask and tool after rotation before descending. No fixed roll angle is reusable
across scenes. The operator diagnosis is visual evidence; the original load
receipts remain `load_event_unclassified`, not certified table contact.

## Fast start in a new place

1. Read the current arm profile and confirm its registered vertical and tool.
2. Localize the target from a currently accepted camera and derive a flange
   hover goal using that tool's geometry; inspect a clear approach and sweep.
3. Under the normal lease, call `move_to_down`, inspect its result and image,
   and separately align the finger opening if needed.

No new physical replay or end-to-end bring-up time was measured for these
wrappers. Their underlying public tool-axis operation reached 0.4 degrees
pointing error during the 2026-10-17 run05 hover. This is a measured continuation,
not a zero-pose replay certification or a successful body grasp.

## What depends on this bench

The run05 evidence used firstbench's side camera; overhead was excluded by the
operator. The helpers contain no bench coordinates, joint poses, fixed vertical,
camera name, gripper offset, or roll angle. Another bench supplies its own valid
profile, target, clearance evidence and roll capability.

Implementation, tests and installation receipts:
`experiments/tool_down_api/`. Shared code: `hub/motion.py`.
