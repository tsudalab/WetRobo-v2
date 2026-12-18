# Fixture API validation, 2026-10-29

The subsequent successful-reference path is implemented in the existing
reach-reviewed-fixture-pose skill. See its
[fast-path evidence](../../reach-reviewed-fixture-pose/references/fast-reference.md).
The final live read-only route used six image patches and18 Cartesian knots;
it planned from current feedback in6.35s without reconstruction/LLM calls or
motion.201 related tests passed. It remains unqualified for physical replay.

This record distinguishes lower-layer physical evidence from the new automatic
composition. No robot movement was requested in this software-portability run.

## Physical baseline

The existing lower APIs placed the empty Piper gripper above the stage centre
and withdrew horizontally before rising. The operator accepted the result.
The entry's native endpoint residual was 5.65 mm and the measured model closing
tilt 0.215 degrees. The modeled lamp underside minus whole-tool top was 73.8 mm;
that is a height-bounds difference, not certified nearest-surface clearance.
Evidence remains in `microscope/microscope_free_space/placement03`.

## New composition on real images

Runs are retained under `microscope/microscope_free_space/portability01`.

| Attempt | Measured result | What it establishes |
|---|---|---|
| `live_observe` | 87.6 s; no movement; automatic polygon included understage mechanisms. | Initial visual selection was wrong despite successful coordinate conversion. |
| `live_observe_reviewed` | Same-exposure annotated review rejected the first selection and corrected it; returned `observed`. | Correction/remeasurement composition actually ran on real frames. Residual grazing-view ambiguity remains. |
| `live_portable_plan` | 139.3 s; real current-state native planner returned `plan_unavailable`; no lease or movement. | Observation, camera authority, reprojection, whole-tool description and native planning are composed; invalid plans are preserved. It is not entry success. |
| `live_final_observe` | 137.5 s; final reviewer rejected a lateral-only edge midpoint as the full requested centre. | Cross-view review exposed the grazing-plane error. The run also exposed a receipt-format bug for `correction.found=false`; fixed and regression-tested. |

In the final example, the two rays from the near-edge-on camera intersected the
saved plane at about 1.03 m and 2.13 m; their 3D midpoint depth was about 1.58 m,
while the raw depth at its pixel was about 1.13 m. These are inconsistent surface
interpretations, not evidence for a new calibration transform. The final code
returns `needs_selection_review` when a reviewer supplies no corrected full
centre. It preserves all measurements and images. No additional physical motion
gate or tolerance was installed in the native robot APIs.

The unaccepted head camera remained RGB-only; its projection reports the native
calibration refusal. No saved SAM pixel, old camera name or unaccepted transform
was promoted to a new target. `same` from the visual reasoner is an interpretation,
not a quantitative fixture-displacement measurement.

## Software checks and transfer status

163 targeted offline tests passed in 1.18 seconds. The native exporter packed
29 files, reported no missing references, and verified every checksum. Installing
that bundle into an empty temporary directory and running its focused tests
passed 35 tests in 0.50 seconds, without loading site hardware or acquiring an arm.

The offline suite exercises 5-, 6- and 7-joint synthetic adapters, different
gravity vectors, camera names, custom tool meshes, native jaw offsets, missing
motion capabilities, same-frame corrections, native failure/unknown outcomes,
read-only lease behavior and current-state retreat. These configurations were
not tested on corresponding physical robots.

The new high-level `execute` and `retreat` compositions have not been physically
qualified. A no-movement plan or offline test does not qualify those phases for
promotion. The bundle is an implementation for supervised local qualification;
the already-proven native lower-layer workflow remains the physical baseline.
In particular, native SO101 still needs its missing path/geometry interfaces.
