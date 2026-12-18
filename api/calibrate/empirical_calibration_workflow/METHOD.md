# empirical_calibration_workflow

**Status: superseded**

Python workflow for local empirical image-motion calibration, independent held-out and actual image-goal verification, same settled frame export, bounded reviewed resume, and phase timing.

## Setup

Run empirical02 on firstbench arm1 side camera with empty gripper, own lease and public Cartesian adapter. Fresh baseline selection, three response poses plus heldout pose and independent image goal. Two pose-bound visual self-part corrections for attached cable/wrist bracket; native and articulated checks rerun with unchanged margins. Public guards unchanged.

## Measured results

Rank 3; heldout 0.172284 px; actual image-goal error 1.080549 px; probe feedback prediction error 1.919790 px. Five online capture gates 0.574779–0.800506 s, sum 3.470361 s. Successful phase sum 123.834707 s, public motion calls 83.061908 s, preflight 24.428962 s. Baseline-to-goal wall time 909.881207 s includes diagnosis/two reviewed resumes, NOT uninterrupted replay. Parking 105.095477 s reached zero. Nine settling/self-mask tests previously passed. No metric/global camera certification, flask transfer or cross-lab replay.

## Verdict

Normal phases now Python; fresh scene selection and false-self-obstacle diagnosis still need judgment. Primary wall-time bottleneck was exception diagnosis; among executed phases it is public motion calls, not capture waits. Keep measured successful phase sum separate from actual wall/replay time.

Tried by labowner on 2026-10-16; last updated by labowner 2026-10-16.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`; left behind: current01/capture.npz, current01/masks.npz, current01/overlay.png, current01/raw.png, current01/sam_overlay.png, empirical01/base/frame.npz, empirical01/base/raw.png, empirical01/base/upright.png, empirical01/image_goal01/move/after.png, empirical01/image_goal01/move/before.png, empirical01/image_goal01/move/sweep/articulated-sweep-1792135333366179369.npz, empirical01/image_goal01/pose/frame.npz, empirical01/image_goal01/pose/raw.png, empirical01/image_goal01/pose/upright.png, empirical01/image_goal_check/tracking-1.png, empirical01/image_goal_check/tracking-2.png, empirical01/image_goal_check/tracking-3.png, empirical01/image_goal_check/tracking-4.png, empirical01/image_goal_check/tracking-5.png, empirical01/image_goal_result.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 42 in `api/calibrate/empirical_image_motion/code/`, 37 in `api/calibrate/position_calibration_sam_cad/code/`, 30 in `api/calibrate/post_motion_settling/code/`.

## Update notes (from the weekly refresh)

- 2026-10-16 (operator): Superseded for calibration on 2026-10-16: the camera transform is written only by the hub's measured calibration (calibrate_camera from the zero pose, rotation fixed by the table normal, judged by table-normal and base-face checks; policy #141). This record stays for its measurements (settling time, image-motion tracking) but is not a way to calibrate or to 'correct' the transform.
