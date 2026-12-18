---
name: timed-gripper-close
description: Use the public Arm.grip duration option when gradual closing is required, with measured per-arm load variation available.
---

# Timed gripper close

Call `arm.grip(ratio, duration_s=1.0)` on your own lease. Read the returned
measured width and verify attachment in pictures; elapsed time alone proves
neither contact nor a grasp. See the common unit's METHOD.md for earlier trials.

## Hindsight

### 2026-12-08 — missing normal-load variation discovered at closure

Arm4's timed close raised `Contact mode requires measured normal-load variation
and torque limits` before any close command. `LoadRiseGuard` reads
`torque_headroom.rise_above_hold_Nm_p99`, not `torque_model.firm_rise_Nm`.
The new needs.json declares the actual fields so lease readiness can mention
them. This is descriptive readiness, not an additional refusal check.

For the rack-tube task, ordinary public `Arm.grip(0)` then worked at the already
reviewed pose. Use that call when gradual closure is not essential; do not add
duration merely by habit. Do not retry an uncertain dispatched close blindly:
this exception was specifically before dispatch. No missing load measurements
were invented and no native guard was changed. The needs declaration has only
offline validation after this edit; no new timed closure was run.
