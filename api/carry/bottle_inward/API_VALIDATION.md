# Measured integration evidence, 2026-10-23

`carry/bring-culture-bottle-front/scripts/measure_and_plan_grasp.py` imports
`measure_scene.measure_scene` then `plan_grasp.plan_grasp`; no lower-stage logic
is copied. CLI compatibility remains. Fixed settings live in a session; varying
points, output, source target, lifts, tilts and yaws are per-call arguments.
Destination trials26/27/29/31 exercised automatic measurement-to-support handoff
and correctly returned measured coordinates plus rejected-pose reasons together.
Missing depth and planner errors retain useful partial receipts.

The site collision switch is honored by the shared articulated audit, self-mask
adapter, cap-loop capture and contact descent. Native live guards are unchanged.
Carry25 and carry28 executed with skipped collision reports and workspace checks.
Carry25 achieved90.8mm robot-x displacement; carry28 settled at robot x0.2628m.
These are historical measurements, not reusable destinations.

Release37 then empty lift38 left the bottle independently standing well inside
the table, reviewed in all three cameras. Evidence:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792689535420456130.png
The earlier first-load event at2.739mm did not certify support. Direct base contact
imagery and the released standing object supplied the placement verification.

Six-axis contact-descent support is retained as a hub patch under
`contact/contact_seek/contact-six-axis.patch`. Measured joint6 stays fixed in its
shared position/axis solver. Collision opt-out still measures the support plane
for load interpretation; it does not build an obstacle cloud.

Validation:69 tests passed across handoff, collision opt-out/workspace, six-axis
contact planning, cap loop/backend and bounded self-mask edge classification.
Continuous cap-loop mode is implemented using Arm.roll_tool_continuous, but this
record does not claim a loaded360degree replay; that physical trial is pending.

API composition policy: import and call lower functions. If a stage is only a
script, expose its function first and keep its CLI as a thin adapter. Future lower
fixes must propagate to upper workflows; do not copy motion/measurement logic.
