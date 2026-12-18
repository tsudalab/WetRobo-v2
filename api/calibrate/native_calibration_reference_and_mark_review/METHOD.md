# native_calibration_reference_and_mark_review

**Status: in_use**

Read-only adapters call hub.calibrate.view_shift and refine_marks; native 16-pose calibrate and fit_marked establish pending camera candidates after physical scene recovery. No alternative calibration or transform installation.

## Setup

Run /home/user/src/google/wetrobo-hub/state/calibration_runs/20261024-153034. Workspace adapters calibrate/position_calibration/reference_shift.py and review_calibration_marks.py. Own lease; normal zero/home. All cameras reviewed.

## Measured results

User approved both head and side candidates from run20261024-153034. Native check-marked head errors0.8/2.5/2.3/0.5mm, side1.4/3.3/1.4/8.7mm, both still_valid. Initial target mismatch was also a cross-view pairing of different flasks, corrected using RealSense RGB. Head local344 rank3 holdout0.569px and image goal1.281px passed. Grasp/transfer not established.

## Verdict

Passing native calibration does not establish correct object correspondence or physical jaw-centre identification; use consistent all-camera identity and per-finger review.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): Original side reference background shift41.7px over40 inliers; head only10 consistent matches so unknown. Corrected cap correspondence had31.628mm distance from each old-reference ray. Native MCP call timed out300s but capture continued: do not redispatch.16 poses saved. Head auto marks: image RMS1.5mm depth5.0mm. Side auto marks: depth126.5mm, refused; manually reviewed central tool marks plus pose13 correction, native refit: image RMS2.2mm depth7.4mm,16 inliers; pose13 image residual6.5px. Bot
- 2026-10-24 (labowner, verdict): Awaiting calibration approval; no claim of task success or ten-second transfers. Native image mark correction recovered side fit without another physical collection.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 43 in `api/calibrate/empirical_image_motion/code/`, 36 in `api/calibrate/position_calibration_sam_cad/code/`, 2 in `api/move/review_empty_upward_retreat/code/`, 57 in `api/calibrate/empirical_calibration_workflow/code/`, 2 in `api/calibrate/local_image_motion_frozen_fit_provenance_20261017/code/`, 30 in `api/calibrate/post_motion_settling/code/`, 2 in `api/see/reviewed_carried_part_identity/code/`, 1 in `api/calibrate/height_preserving_local_image_hover/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (labowner): what (as this caller put it): Reuse native calibration records, review bad auto marks with native refine_marks, then native held-out tests; local task image response remains separate.
- 2026-10-24 (review, from a session): (native_calibration_reference_and_mark_review) in_use: Sixteen poses were collected despite a 300 s response timeout. Side auto-mark depth RMS was about 126.5 mm; native remarking yielded 2.2 mm image-fit RMS and 7.4 mm depth RMS. Approved head/side calibrations later passed held-out checks with maximum errors of 2.5 and 8.7 mm respectively. Use the hub's measured workflow and independent validation; a low fitted error or table-normal check alone does not establish target correspondence.
- 2026-10-29 (review, from a session): (native_calibration_reference_and_mark_review) in_use: Across the saved 16-pose record, an initial approximately 40 mm arm move corresponded to approximately 83 mm of depth-derived landmark motion. Historical and current image displacement were both approximately 34 px, despite recorded gripper depth changing from approximately 0.83 m to 1.29 m. Camera reconnection did not resolve the discrepancy; calibration remained unrecovered and no arm motion occurred. Use for read-only diagnosis of inconsistent calibration evidence; these observations do not establish a corrected transform or authorize metric manipulation. Use instead: Use the hub's
