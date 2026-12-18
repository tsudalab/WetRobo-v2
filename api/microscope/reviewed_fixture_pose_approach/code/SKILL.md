---
name: reach-reviewed-fixture-pose
description: Revisit an operator-reviewed Cartesian tool pose near an unchanged fixture after image correspondence and fresh public path checks. Use for a photographed successful approach; does not certify payload clearance or placement.
---

# Reach a reviewed fixture pose

Entry: `scripts/audit_fixture_pose.py` (also in the workspace experiment), followed by
`experiments/position_calibration/move_capture.py --approach-report ...`.
The first is read-only; the second dispatches only through the site's public
Cartesian/tool-axis adapter with its normal native and articulated checks.
Run from the workspace root or supply `--workspace-root`; the workspace must
provide `experiments/molmo_er_grasp/validate_pose.py` and the motion adapter.

Use an actual recorded observation corresponding to the operator's photograph,
including measured flange position and tool axis. A photograph alone supplies
neither coordinates nor joint angles. Capture the current scene, confirm the
same fixture and camera, then select two distinct visible fixture patches.

```bash
python experiments/microscope_stack/audit_fixture_pose.py \
  --hub-root HUB --reference OLD_OBSERVATION --current NEW_OBSERVATION \
  --fixture-box U0 V0 U1 V1 --fixture-box U2 V2 U3 V3 --output RUN/audit
```

The normalized upright boxes are selected from these observations. The audit
allows only subpixel intrinsic drift (corner-ray shift at most 0.5 px) and
template matches at least 0.9 with at most 3 px translation. It does not modify
camera calibration. Inspect any refusal instead of weakening the match gates.
If the fixture moved, measure its new target through the accepted camera model;
this same-scene shortcut no longer applies.

After both checks pass, use the fresh audit's candidate with the existing
guarded motion adapter and publish its post-motion image. Inspect the actual
tool/fixture relationship. Empty-tool success cannot authorize a loaded move;
recheck the whole carried object and support before placement or release.

## Fast start in a new place

Verify the site's calibration and public adapters, record a reviewed approach
there, and capture the current fixture before using the command above. Do not
bring another bench's pose, image boxes or joint values. The invocation is short;
cross-site setup and total motion time have not been benchmarked.

## Evidence and bench dependencies

The 2026-10-17 run09 matched two microscope patches at zero-pixel shift with
scores 0.946 and 0.945. A fresh tool sweep passed, and the public move reached the
operator's reviewed stage vicinity; the side image showed the empty fingers
just above the stage. Wrist roll had changed since the old observation, so the
same tool axis did not promise identical finger roll. This is a measured
same-scene continuation, not a loaded placement or a clean replay certification.
