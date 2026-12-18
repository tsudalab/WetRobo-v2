# Observe the moving fingers

`calibrate_mount_run.py::record_mount` imports the hub's existing stationary
open/close/open measurement with `wrist_turns_rad=(0.,)` and `record=False`.
Use only at an image-reviewed clear pose with an empty open gripper and own
lease. The native API retains all gripper/arm guards. This records evidence;
it never adopts a mount angle or camera transform.

```sh
python experiments/flask_grasp/calibrate_mount_run.py \
  --hub-root HUB --arm ARM --camera side --companion-camera head --output NEW_RUN
```

Companion camera publications are collected concurrently at each native capture.
`report.json` contains endpoint feedback, each frame time and original image
links. They are not hardware synchronized. Endpoint joint agreement alone does
not prove continuous stillness. A partial failure is saved and never retried.

Inspect these observations with the existing
`experiments/microscope_to_table/review_fingers.py --record NEW_RUN/head.json
--camera head --hub-root HUB --box U0 V0 U1 V1 --output NEW_REVIEW`.
This reviewer also accepts `--capture-first`, `--capture-second` and `--regions`
for two existing stationary multiview reports. That branch imports the new
`position_calibration.compare_capture_pair` helper, checks the measured arm pose,
preserves source hashes and reports changed pixels at a named intensity threshold.
It has no repeated-open noise reference and does not identify fingers automatically.

Physical evidence 2026-10-24: `microscope_to_table_20261024/finger137` captured
13 frames per camera, unchanged endpoint joints, and restored opening to 0.99.
Native coarse mount estimate was 35 degrees; it was **not adopted**. Actual
open/closed/open images showed that the long rightmost black feature in the head
view is largely static. Using it as the finger tip had produced incorrect target
corrections. The moving pads were below the wrist in that particular view.
These image coordinates are not reusable at another pose.

After identifying actual moving tips, preview138's two-ray residual was 0.983 mm.
Hover139 left the flask visibly unchanged; descent140 moved it slightly and was
followed by a fresh stationary per-finger review141. Close142 stopped at ratio
0.5086 (about36 mm), and lift143 raised the same entire larger flask in side
imagery. The flange rose about35 mm for a40 mm request, so native goal tolerance
was not met. This establishes that grasp, not a microscope placement or ten-second
transfer. Calibration and guard settings were unchanged.

Hardware-free validation: recorder test verifies zero wrist turns, no calibration
recording, companion evidence and final state; three pair tests verify change
measurement, pose rejection and invalid thresholds. Related vertical-move tests
cover passing the `approach` phase through to the existing contact monitor.
