# Arm.recover_joint_bounds

**Status: in_use**

Restore measured joints to modeled bounds after an out-of-bounds settled pose blocks ordinary planning.

## Measured results

The operator-specified call returned recovered: True; joint 5 changed from −1.21585 to −1.19031 rad and all joints were reported within modeled limits. The bottle session also reported successful recovery while holding the payload.

## Verdict

Use the shared recovery operation when measured joint-bound excursions prevent ordinary motion; distinguish this from Cartesian workspace recovery.

Tried by review, from a session on 2026-10-19; last updated by review, from a session 2026-10-19.

## Update notes (from the weekly refresh)

- 2026-10-22 (review, from a session): (Arm.recover_joint_bounds) in_use: With the bottle held, immediate recovery success was followed by settled drift outside the model range. An adjusted recovery margin eventually kept the settled reading inside bounds and allowed the carry to continue. Use with a settled post-recovery measurement; immediate completion alone did not establish a durable in-bounds state in this trial.
- 2026-10-24 (review, from a session): (Arm.recover_joint_bounds) tried: Joint 5 remained at approximately 1.326799 rad while load increased to about -2.20 Nm, producing a no-response fault. No successful wrist recovery was established. Treat increasing load without joint response as a failed recovery requiring contact diagnosis; this API does not provide Cartesian workspace recovery. Use instead: Arm.back_inside for its separately demonstrated Cartesian-bound case; operator recovery for unresolved physical contact..
