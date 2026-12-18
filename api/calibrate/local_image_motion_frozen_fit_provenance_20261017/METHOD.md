# local_image_motion_frozen_fit_provenance_20261017

**Status: tried**

Extend existing empirical image-motion workflow to keep independently held-out calibration provenance when refreshing observation with a frozen Jacobian; measured-motion optical-flow initialization, target-contact and reviewed attached-part support in guarded move_capture.

## Measured results

Live fit rank3, held-out error1.791px. Refreshed frozen fit led to actual free-space probe goal error0.959px; measured-feedback prediction error2.143px. Near-grasp extrapolated anchor prediction error3.233px and missed grasp show limitation: housing-feature accuracy does not certify actual fingertip/cap depth overlap. Six focused regression tests pass, changed modules compile, git diff --check passes. functools.wraps preserves native path signature detection for table_point with reviewed self masking.

## Verdict

Useful local free-space correction only. Keep independent probe evidence distinct from fitted prediction; never promote extrapolated housing anchor or assumed cap height to grasp certainty. Native calibration and guards remain unchanged.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`; left behind: current01/capture.npz, current01/masks.npz, current01/overlay.png, current01/raw.png, current01/sam_overlay.png, empirical01/base/frame.npz, empirical01/base/raw.png, empirical01/base/upright.png, empirical01/image_goal01/move/after.png, empirical01/image_goal01/move/before.png, empirical01/image_goal01/move/sweep/articulated-sweep-1792135333366179369.npz, empirical01/image_goal01/pose/frame.npz, empirical01/image_goal01/pose/raw.png, empirical01/image_goal01/pose/upright.png, empirical01/image_goal_check/tracking-1.png, empirical01/image_goal_check/tracking-2.png, empirical01/image_goal_check/tracking-3.png, empirical01/image_goal_check/tracking-4.png, empirical01/image_goal_check/tracking-5.png, empirical01/image_goal_result.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 43 in `api/calibrate/empirical_image_motion/code/`, 59 in `api/calibrate/empirical_calibration_workflow/code/`, 37 in `api/calibrate/position_calibration_sam_cad/code/`, 30 in `api/calibrate/post_motion_settling/code/`.
