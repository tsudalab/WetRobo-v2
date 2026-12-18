# empty_public_tool_axis_withdrawal

**Status: interrupted** — use instead: After onsite recovery and personnel clearance, freshly inspect arm/scene and use public startup, runtime localization and reviewed grasp APIs; do not replay failed trajectory.

Extend existing recover_empty.py with measured-axis Cartesian withdrawal, dry-run and combined fresh before/after snapshot receipt through public Arm.move_by; no raw joint commands.

## Setup

Operator confirmed open fingers not hooked at microscope. Vertical fixed-pointing retreat planning failed; public wrist-bounds recovery produced no tracking response. Own lease and calibrated head/side; RealSense RGB only.

## Measured results

Wrist recovery329 q5 remained1.326799rad; torque approximately-2.20Nm while stalled. Withdrawal331 requested60mm opposite tool axis(up52.445mm), first pass achieved[-8.4,-2.3,-3.5]mm before q2 torque-4.489Nm. Native30mm upward detour also contacted. Final residual65.23mm; call8.469s, failed retreat. Microscope visibly shifted; public stop and event saved. Four offline tests pass.

## Verdict

Failed near-microscope recovery; not a proven retreat or ten-second transfer. Operator can provide onsite recovery; waiting for completion confirmation. No motion pending that confirmation.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/bottle_to_front`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 3 in `api/carry/deterministic_object_transfer_workflow/code/`, 8 in `api/carry/culture_medium_bottle_front_transfer/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (empty_public_tool_axis_withdrawal) rejected: A requested 60 mm withdrawal initially moved approximately [-8.4,-2.3,-3.5] mm, triggered contact near -4.489 Nm on joint 2 and shifted the microscope. An internal upward detour also contacted; the failed retreat took 8.469 s. Do not replay this failed fixture retreat; obtain a new contact assessment and recovery path after physical recovery. Use instead: Operator-assisted fixture-contact recovery followed by fresh scene measurements..
