# Run06 continuation, 2026-10-22

Previous goal turn classified as progress: supported release, actual approaches,
and a checked zero-response refinement changed the next action. This turn did
not repeat that stalled endpoint.

All3 runtime calibration checks pass: side0.26deg, head0.58deg, RealSense3.61deg.
Current measured q6 remains excluded from normal control; temporary qualified
roll procedure is unchanged and has not been invoked here. Credited cap/object
rotation remains0deg of720deg; no `roll_tool_by` command issued in this run.

New cap correspondence in `cap_measure/report.json`: head/side ray residual2.188mm,
current target replaced the displaced old target. `top35/approach/report.json`
records actual movement with native and articulated checks passed (29.5mm
articulated clearance). Planned downward error1.363deg, measured after settling
3.753deg; positional residual6.36mm. All3 `after35` panels and individual original
images reviewed. Bottle remains upright on table; open fingers are beside cap,
with tips near the neck/shoulder. Closure and attachment remain unverified.

`downward_height.json` repeats the read-only multistart model diagnostic: found
strict-down candidates have maximum observed flange height4.803mm below this
35mm-seating target. This is a model optimization result, not measured physical
travel or a certified global bound. It does not authorize changing model or
actuator limits. Deeper seating could reduce cap-wall overlap and cause shoulder
grasp, so it must not be accepted from numerical reachability alone.

The operator was asked asynchronously whether the final pointing acceptance
should remain2deg or permit5deg for this trial after actual all-view finger
review. No answer has arrived as of this record. The2deg default remains active;
elapsed time or a preselected option is not permission. User's directly-above
requirement and all native torque/tracking/workspace/lease guards remain.

Current concrete blocker is unachieved downward criterion after actual public
motion; same small correction already yielded zero movement in run05. This is
the second consecutive goal turn ending with that criterion unmet. Goal remains
active; do not count this as completed720 or declare blocked before required
three-turn audit. Awaiting the user's criterion clarification is an external
dependency, not a live actuator process. No motion process remains running.
