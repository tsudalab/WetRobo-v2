---
name: reach-reviewed-fixture-pose
description: Register a successful empty-tool fixture approach, compare current support and overhead images, and return in one native Cartesian path; route substantial scene changes to fresh reconstruction. Does not certify payload clearance or placement.
---

# Reach a reviewed fixture pose

## Successful-reference fast path

Use `scripts/reach_reference.py` functions `register_fixture_success` and
`reach_cached_fixture`, exposed through `reviewed_vertical_move` as
`register_fixture_success(...)` and `approach_fixture(reference=..., ...)`.
See [fast-reference.md](references/fast-reference.md) for the schema and example.

Register only an actually executed, image-reviewed success. The reference saves
the measured Cartesian entrance and endpoint, full tool orientations, aperture,
local hardware/camera identity, and selected fixture/overhead image patches.
On return it captures once, measures patch shifts, and plans from current arm
feedback. A matching scene uses one native `move_path` call through the entrance
and final pose, followed by existing all-camera evidence/event handling. It does
not run the reconstruction or LLM centre selector again.

The user requested reuse unless the fixture moves substantially (2026-10-29;
policy41). `large_shift_fraction` is an explicit per-reference routing hypothesis,
relative to the shorter image side. Similarity, intrinsics and aperture criteria
also select a route; they are not extra controller restrictions. The legacy
3px/5px limits below do **not** govern this new path. Large change, occlusion or
changed hardware routes to fresh geometry through `fallback(context)`, or the
existing `reconstruction_options` path. Never pass a displaced saved model as
fresh reconstruction. If no refresh adapter is configured, return its reason and
images as `needs_remeasurement`. Unknown motion/contact never triggers a second
automatic attempt, and a commanded target never registers itself as success.

The coordinates stay local. Transfer the API to another lab and register that
lab's own first success; do not ship this bench's reference as a target there.
The native path API must support `tool_rotations`; an older driver reports that
capability difference and takes the ordinary measurement path. The incremental
native extension is in `references/tool-rotations.patch.txt`; it reuses the existing
rotation IK objective and native stream, without new guards or joint replay.

## Historical strict audit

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
defaults to intrinsic drift at most0.5px at image corners. An explicitly reviewed
`--intrinsic-tolerance-px 1 --intrinsic-review ...` allows up to1px for a bounded
same-camera reference comparison; retain the original two template matches at
least0.9 and at most3px translation. This task-level reference criterion does not
change accepted camera calibration or authorize moved-camera reuse. Inspect actual
object displacement separately. Native multiview `raw.png` observations are accepted
using their recorded display rotation. `--solver position_axis` uses the public
position/axis planner. `candidate.json` is a hypothesis for the guarded motion
adapter, never a motion approval by itself.
If the fixture moved, measure its new target through the accepted camera model;
this same-scene shortcut no longer applies.

After both checks pass, use the fresh audit's candidate with the existing
guarded motion adapter and publish its post-motion image. Inspect the actual
tool/fixture relationship. Empty-tool success cannot authorize a loaded move;
recheck the whole carried object and support before placement or release.

## Fast start in a new place

`scripts/reach_reference.py` composes current capture, reference/IK comparison and
the existing guarded move. It defers the duplicate preview path audit to the
executor, which still checks both native and articulated geometry immediately
before motion. The result contains stage times and final image links. An optional
`--vertical-offset-m` derives an elevated reference from runtime vertical rather
than copied coordinates. All object and final-contact reviews still apply.

Reference patch translation defaults to3px. For an explicitly reviewed small
reference discrepancy with passing physical calibration checks,
`--fixture-shift-tolerance-px` accepts at most5px and requires the recorded
`--intrinsic-review` reason. This permits a candidate approach, never a claim
that the camera or object did not move, or that the final grasp is centered.

Verify the site's calibration and public adapters, record a reviewed approach
there, and capture the current fixture before using the command above. Do not
bring another bench's pose, image boxes or joint values. The invocation is short;
cross-site setup and total motion time have not been benchmarked.

## Evidence and bench dependencies

On2026-10-29 the accepted `placement03/centre04_entry` was registered, then
compared with fresh live images and planned from the parked arm in6.35s,
retaining18 Cartesian knots including the measured entrance and final pose.
Six support/overhead/base patches across two cameras matched at0px shift,
scores0.967–0.994. Native planning returned valid; no lease or motion was used.
This verifies registration, fresh comparison and plan composition, **not** the
new fast-return execution. The201-test offline suite covers small/large/overhead-only shifts,
changed hardware/opening/payload, occlusion, uncertain outcomes and one dispatch.

The 2026-10-17 run09 matched two microscope patches at zero-pixel shift with
scores 0.946 and 0.945. A fresh tool sweep passed, and the public move reached the
operator's reviewed stage vicinity; the side image showed the empty fingers
just above the stage. Wrist roll had changed since the old observation, so the
same tool axis did not promise identical finger roll. This is a measured
same-scene continuation, not a loaded placement or a clean replay certification.
