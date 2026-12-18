# level_jaw_empirical_calibration_20261107

**Status: in_use**

Extend the existing empirical-image-calibration entrypoint with native level-closing collection/probe paths, and refresh post-sample settling through the existing no-motion capture API. Reuse all existing tracking, IK, public motion and frozen-fit provenance code.

## Setup

Entry: calibrate/position_calibration/calibration_workflow.py --level-config CURRENT_JSON. Runtime vertical and measured baseline define excursions; no camera transform change. Experiments/microscope_imaging_20261107 contains all run evidence.

## Measured results

Near-map11 completed on real arm after reviewed resume, without replaying move1. Rank3; held-out0.765508px; image-goal1.967928px; measured-feedback prediction1.283939px;95 inliers; background max0.351349px. Original2px image-goal criterion passed. Probe model/encoder closing tilt max0.495783deg. Workflow wall250.860s including interruption/diagnosis; baseline-to-probe296.293s. Related tests21 passed. Commit72db5370; promotion20261107-labowner-8f8748 taken in, hub commit15226a2a. Failed full-rotation CLI branch removed before promotion. Flask transfer and automatic cycle remain unproven.

## Verdict

Validated local image workflow with level-closing task configuration; not a global camera transform or grasp/placement certification.

## Earlier results and verdicts

- 2026-11-07 (labowner, results): Full-rotation local-map01 stopped at wrist5.066Nm, orientation error21.878deg. Level local-map02 maximum encoder/model tilt0.685deg, reviewed held-out error6.100px. Local-map03 held-out1.457px; actual image goal2.038px failed original2px criterion. Later frozen refresh1.909px goal/3.279px prediction. Near-map11 first15mm motion completed, then0.00381rad joint settling triggered legacy collector refusal; existing collector now remeasures instead of repeating travel. Near-map11 resumed; result pen
- 2026-11-07 (labowner, verdict): Experimental local correction only. Preserve failed criteria and uncertain contact; no promotion or global calibration claim.

Tried by labowner on 2026-11-07; last updated by labowner 2026-11-07.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 43 in `api/calibrate/empirical_image_motion/code/`, 36 in `api/calibrate/position_calibration_sam_cad/code/`, 2 in `api/move/review_empty_upward_retreat/code/`, 9 in `api/calibrate/native_calibration_reference_and_mark_review/code/`, 57 in `api/calibrate/empirical_calibration_workflow/code/`, 30 in `api/calibrate/post_motion_settling/code/`, 2 in `api/see/reviewed_carried_part_identity/code/`, 1 in `api/calibrate/local_image_motion_frozen_fit_provenance_20261017/code/`, 1 in `api/calibrate/height_preserving_local_image_hover/code/`.

## Update notes (from the weekly refresh)

- 2026-11-07 (labowner): what (as this caller put it): Existing empirical-image-calibration workflow extended with native level-closing collection and probe, plus no-motion observation refresh after settling. Reuses lower motion, capture and tracker APIs unchanged.
- 2026-11-07 (review, from a session): (level_jaw_empirical_calibration_20261107) in_use: An initial probe failed at 5.07 Nm with 21.9° rotation error. Four later sampling moves stayed below 0.69° modeled jaw tilt; the larger map failed at 6.1 px held-out error. A smaller map had 1.46 px held-out but 2.04 px physical error. The near-target map passed at 0.77 px held-out and 1.97 px physical error; the tested extension was promoted. Use a physically validated local map for bounded image corrections while checking contact geometry separately; it does not replace metric camera registration. Use instead: For failed maps, recollect and validate a suitable local region through th
