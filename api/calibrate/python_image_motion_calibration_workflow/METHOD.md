# Python image-motion calibration workflow

**Status: in_use**

Runs local image-motion measurements, settling checks, held-out validation, resumable stages and timing; its pixel results do not certify the camera's 3D transform.

Tried by review, from labowner on 2026-10-16; last updated by review, from labowner 2026-10-16.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`; left behind: current01/capture.npz, current01/masks.npz, current01/overlay.png, current01/raw.png, current01/sam_overlay.png, empirical01/base/frame.npz, empirical01/base/raw.png, empirical01/base/upright.png, empirical01/image_goal01/move/after.png, empirical01/image_goal01/move/before.png, empirical01/image_goal01/move/sweep/articulated-sweep-1792135333366179369.npz, empirical01/image_goal01/pose/frame.npz, empirical01/image_goal01/pose/raw.png, empirical01/image_goal01/pose/upright.png, empirical01/image_goal_check/tracking-1.png, empirical01/image_goal_check/tracking-2.png, empirical01/image_goal_check/tracking-3.png, empirical01/image_goal_check/tracking-4.png, empirical01/image_goal_check/tracking-5.png, empirical01/image_goal_result.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 42 in `api/calibrate/empirical_image_motion/code/`, 63 in `api/calibrate/empirical_calibration_workflow/code/`, 37 in `api/calibrate/position_calibration_sam_cad/code/`, 30 in `api/calibrate/post_motion_settling/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (Python image-motion calibration workflow) tried: One four-pose collection took 42.53 s but failed its 9.467 px holdout. Calibration115 achieved 0.756 px held-out prediction but missed a 2 px physical goal criterion at 2.337 px. Probe116 retained the original frozen Jacobian and achieved approximately 1.4 px goal error, 26 inliers, 0.133 px prediction error and 0.079 px background shift. Keep prediction-fit and actual image-goal verdicts separate; a successful local probe does not establish fingertip identity or authorize changing the global transform.
- 2026-10-24 (review, from a session): (Python image-motion calibration workflow) tried: One trial achieved 0.54 px held-out and 1.24 px physical target error; a later downward-pose trial achieved 0.57 px and 1.28 px. Subsequent approaches still produced one-sided cap contact. Use for local image-motion prediction, while separately checking object identity, height, actual pad-gap centre and opposing contacts.
