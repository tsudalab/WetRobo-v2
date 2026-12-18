---
name: reviewed-fixture-contact
description: Approach a large fixed fixture or grasp target with public load monitoring instead of repeatedly stopping for geometric proximity. Use during reach, alignment and retreat with an established contact policy; verify displaced targets and support separately.
---

# Contact-aware approach

Labowner's standing policy (2026-10-19): near a large fixed object such as the
microscope, proceed until load rises; contact with the flask being grasped is
expected. Reuse this authorization for applicable tasks rather than asking again
or repeatedly searching for a route that never approaches the fixture.

Read runtime robot facts and calibration readiness. Inspect one fresh image,
identify the grasp target and large fixed fixture, and plan a short purposeful
approach with the public Cartesian API. Run native path and articulated checks
once. Classify proximity findings against the image: the intended fixture or
target may be an authorized contact. Unrelated or unidentified objects, invalid
IK, workspace violations, tracking faults and stop requests remain real blockers.
Geometric proximity alone is not measured pressure.

Use `Arm.tabletop_contact('approach'|'align'|'retreat')` around the public move.
Preserve every torque, tracking, workspace and lease guard. Stop and hold on a
load event; inspect rather than repeatedly pressing. An applicable authorized
move needs no repeated user confirmation. Keep routine checks and execution in
Python; use model reasoning for object selection or changed evidence.

After each move, publish a fresh settled image and review the object. A light flask
can move or fall before arm torque crosses the threshold. If it moved, discard
the previous target and reobserve before advancing or closing. Review both fingers
before closing and verify the lift before carrying. Occlusion, horizontal
appearance, or no load fault do not certify support. Verify the broad face actually
rests on the destination and remains there after the gripper clears it.

## Reusable API

[scripts/contact_policy.py](scripts/contact_policy.py) provides:

- `decide_contact_motion(review)`: classify the current scene without hardware.
- `move_with_contact_monitor(arm, delta_m=..., tool_axis=..., review=..., phase=...)`:
  one public guarded move, hold on completion/failure, no retry. The caller captures
  and reviews a new image before another motion.

See [references/api.md](references/api.md) for the schema and short example.
The API does not replace image review, caller-owned lease, or the site's adapter.

## Observed trial and limits

The 2026-10-19 microscope trial completed empty orientation and approach moves
under load monitoring. The target tipped without a load fault; the operator then
reported it fell behind the microscope. Placement failed. The earlier claim that
it remained on the stage was incorrect. Preserve the faster contact-aware policy,
but do not promote this trial as a successful grasp, placement, or force-controlled
push. Arm torque was the sensor; fingertip pressure was unavailable.

## Fast start in a new place

Reuse this policy and API. Read local guards and accepted calibration, identify
the actual fixture/target, obtain current pose and geometry, then execute one
bounded load-monitored move and review its image. Reuse valid measurements;
do not rebuild a scene or recalibrate just because a proximity check flags the
intended contact. Cross-lab bring-up time has not been measured.

The earlier workspace CLI `experiments/camera_near_flask/execute_reviewed_contact.py`
uses Firstbench's clockwise-90-degree side image and reviewed pixel boxes. It is a
site adapter, not the portable API. Never copy its run pixels or target poses.
