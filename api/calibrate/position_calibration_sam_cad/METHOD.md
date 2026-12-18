# position_calibration_sam_cad

**Status: superseded** — use instead: empirical_image_motion for local image positioning; keep global camera/depth calibration separate. Actual image-goal error 1.232 px with 45 feature inliers; no global transform registration or flask transfer.

Diagnose and recalibrate side camera against runtime production arm CAD and measured joints; SAM-first arm surfaces, held-out gripper and independent Cartesian pose, then paired finger-motion silhouettes.

## Setup

Own arm1 lease; hub zero/home reset; stale side broker recovered. Guarded public +80 mm/-80 mm Cartesian motions and stationary empty open/close only. Complete evidence and runnable candidates under calibrate/position_calibration; no camera/anchor/profile registry writes.

## Measured results

ICP low home medians 2.47/1.98 mm failed independent extrinsic consistency (41.0 mm, 3.39 deg). Tool RGB candidate held-out IoU .660/p95 6 px but depth median 29.7 mm. Paired finger fit IoU .748 failed held-out p95 5/8 px. Full arm silhouette held-out IoU .758/p95 6 px and tool depth median 5.51 mm, but forearm depth median 31.6 mm and held-out moving-finger p95 12.38/11.85 px. Two native coarse mount readings 40 deg; registered 42.104 deg unchanged. Final measured arm stationary/open near home at [0.3002,0.0396,0.8268] m; flask untouched. Scripts compile. README records inherited overwritten derived-validation report and retained raw data for reproduction.

## Verdict

Operator corrected the model-first premise. The claim that a new calibration tag was required was premature. Actual feature-motion calibration subsequently produced a validated local image correction without a new physical reference.

## Earlier results and verdicts

- 2026-10-16 (labowner, results): Home arm-surface ICP medians 31.7/41.3 mm -> 2.47/1.98 mm, but independent pose extrinsics disagree 41.0 mm / 3.39 deg. Tool-only RGB fit held-out IoU 0.660, mean 0.916 px, p95 6 px; held-out tool depth median 29.7 mm. Native stationary mount check 40 deg (5-degree resolution), existing registered value 42.10 deg. Paired finger-motion fit underway.
- 2026-10-16 (labowner, verdict): Do not register depth-only ICP: low surface residual does not validate camera pose. Independent metric validation still required.
- 2026-10-16 (labowner, setup): calibrate/position_calibration. Own arm1 lease; hub zero/home completed. Only guarded public +80 mm and -80 mm Cartesian translations and stationary empty gripper open/close; no calibration registry writes yet.
- 2026-10-16 (labowner, verdict): No candidate independently validates across depth, whole-arm image and moving fingers. Calibration remains incomplete; do not use candidate transforms for reaching. Need independent rigid tool reference/known geometry to distinguish camera pose from model/depth errors; native named-gripper detector currently mistakes shoulder for gripper.

Tried by labowner on 2026-10-16; last updated by labowner 2026-10-16.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`; left behind: current01/capture.npz, current01/masks.npz, current01/overlay.png, current01/raw.png, current01/sam_overlay.png, finger_records/mount-measure-1792133377308270298-closed.jpg, finger_records/mount-measure-1792133377308270298-image-fit-regions.jpg, finger_records/mount-measure-1792133377308270298-image-fit.jpg, finger_records/mount-measure-1792133377308270298-open.jpg, finger_records/mount-measure-1792133377308270298-open_again.jpg, finger_records/mount-measure-1792133377308270298-validate-regions.jpg, finger_records/mount-measure-1792133377308270298-validate.jpg, finger_records/mount-measure-1792133377308270298.npz, finger_records/mount-measure-1792133500246646155-closed.jpg, finger_records/mount-measure-1792133500246646155-open.jpg, finger_records/mount-measure-1792133500246646155-open_again.jpg, finger_records/mount-measure-1792133500246646155-validate-regions.jpg, finger_records/mount-measure-1792133500246646155-validate.jpg, finger_records/mount-measure-1792133500246646155.npz, fit01/fit_overlay.png).

## Update notes (from the weekly refresh)

- 2026-10-16 (labowner): what (as this caller put it): SAM-first exact production CAD camera calibration audit, including independent Cartesian posture and paired moving-finger validation.
- 2026-10-16 (labowner): what (as this caller put it): Prior SAM/CAD camera-pose fitting attempt with inconsistent independent depth and finger checks.
- 2026-10-16 (operator): Superseded for calibration on 2026-10-16: the camera transform is written only by the hub's measured calibration (calibrate_camera from the zero pose, rotation fixed by the table normal, judged by table-normal and base-face checks; policy #141). This record stays for its measurements (settling time, image-motion tracking) but is not a way to calibrate or to 'correct' the transform.
