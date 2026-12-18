# height_preserving_local_image_hover

**Status: interrupted**

Extend existing probe_image_goal with runtime-vertical-constrained local image positioning and optional same-camera table-normal/depth hover projection. Reuse public move_capture. RealSense camera-frame depth heights via measure_scene; no RealSense robot transform.

## Setup

Approved native head/side calibration, same empty down-pointing tool. Local head344 and RS353 sampled measured Cartesian responses. Multiple flask identities reviewed across head, side and RealSense.

## Measured results

Three offline geometry tests passed. Head348 horizontal command64.8mm, public call12.09s, held-out prediction1.60px; image goal about3.41px. RS353 affine holdout2.372px failed; similarity1.077px. RS356 actual hover about2.74px from goal, prediction3.89px. Treating mean outer fingertip surface as gap centre failed: descent350 pushed cap; depth358 plus staged359/360 contacted shoulder and tilted flask. Both events marked and followed by empty upward retreats. No grasp or transfer. Aperture363/364 commanded0.5/1, measured0.502857/0.991429, physical gap remains visually unresolved.

## Verdict

Use only as local empty-hover correction. Do not infer grasp readiness from pixel alignment or outer-finger depth midpoint. Final descent must be staged per operator policy301; continue only after actual aperture and per-finger geometry are understood.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 43 in `api/calibrate/empirical_image_motion/code/`, 9 in `api/calibrate/native_calibration_reference_and_mark_review/code/`, 37 in `api/calibrate/position_calibration_sam_cad/code/`, 2 in `api/move/review_empty_upward_retreat/code/`, 57 in `api/calibrate/empirical_calibration_workflow/code/`, 2 in `api/calibrate/local_image_motion_frozen_fit_provenance_20261017/code/`, 30 in `api/calibrate/post_motion_settling/code/`, 2 in `api/see/reviewed_carried_part_identity/code/`.

## Upstream

- https://github.com/agilexrobotics/piper_sdk/blob/master/asserts/V2/INTERFACE_V2.MD

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (height_preserving_local_image_hover) interrupted: RealSense estimated cap surface height near 22 mm and fingertips about 63 mm above it, leading to an approximately 65 mm lateral correction. Later descents displaced and tilted the flask; no grasp or transfer was completed in that trial. Use height-aware correction as an approach estimate, followed by actual pad and target review; it does not certify physical centring. Use instead: Per-finger review and fresh target localization after any contact..
- 2026-10-31 (review): no change since 2026-10-24 through 2026-10-31: latest Piper SDK prerelease [0.7.0a1](https://github.com/agilexrobotics/piper_sdk/releases/tag/0.7.0a1), dated 2026-10-14, already added V3 support for firmware ≥1.8-8, removed MotorMaxSpdSet argument defaults, and moved asserts/ documentation to assets/; the successor SDK [pyAgxArm](https://github.com/agilexrobotics/pyAgxArm) also predates the record, with its latest commit on 2026-10-15 and no subsequent commits found in either repository. The verdict remains unchanged: local empty-hover correction only, with actual aperture and per-finger geometry understood before staged descent under policy301.
- 2026-11-07 (review): no change since 2026-10-24: no subsequent upstream commits or releases; latest [0.7.0a1](https://github.com/agilexrobotics/piper_sdk/releases/tag/0.7.0a1), dated 2026-10-14, already introduced V3 support for firmware V1.8-8+ and the breaking requirement to supply both MotorMaxSpdSet arguments explicitly. The supplied document moved from asserts/ to [assets/](https://github.com/agilexrobotics/piper_sdk/blob/master/assets/V2/INTERFACE_V2.MD) before the record date; verdict unchanged—local empty-hover correction only, with staged descent under policy301 after actual aperture and per-finger geometry are understood.
- 2026-11-07 (review, from a session): (height_preserving_local_image_hover) tried: The corrected hover reached approximately 0.76 px image-marker error, but the subsequent descent and stationary closure still missed the cap. Use for the measured image-alignment component only; require independent pad-to-cap depth and opposing-contact review before closing. Use instead: Actual moving-finger identification and reviewed opaque-cap/pad measurements for unresolved contact geometry..
- 2026-11-24 (review): no change since 2026-10-24, but the latest SDK prerelease, 0.7.0a1 (2026-10-14), already introduced V3 for firmware V1.8-8+, removed MotorMaxSpdSet argument defaults, and renamed asserts/ to assets/, explaining the supplied URL's 404 ([release](https://github.com/agilexrobotics/piper_sdk/releases/tag/0.7.0a1)). Update the reference to [assets/V2/INTERFACE_V2.MD](https://github.com/agilexrobotics/piper_sdk/blob/master/assets/V2/INTERFACE_V2.MD) and explicitly supply motor and firmware-dependent raw speed when upgrading; these compatibility details do not change the local-empty-hover-only verdict.
- 2026-12-01 (review): no change since 2026-10-24: SDK 0.7.0a1 was released earlier, on 2026-10-14, adding V3 support for firmware V1.8-8+, removing MotorMaxSpdSet defaults and renaming asserts/ to assets/, which explains the supplied URL's 404 ([release](https://github.com/agilexrobotics/piper_sdk/releases/tag/0.7.0a1)). Update the reference to the [assets/V2 documentation](https://github.com/agilexrobotics/piper_sdk/blob/master/assets/V2/INTERFACE_V2.MD); these pre-existing compatibility changes do not alter the empty-hover-only verdict.
