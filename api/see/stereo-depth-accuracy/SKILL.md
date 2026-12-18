---
name: stereo-depth-accuracy
description: Compare D405 native depth and FoundationStereo on synchronized publications against closed-tip contacts. Includes offline rescoring and colour-to-left pixel checks.
---

# D405 depth accuracy

Read [REPORT.md](REPORT.md). This is supervised metrology. The comparison does not execute grasps. From this directory use the hub Python environment with OpenCV, SciPy, NumPy and Pillow. On this run that was `~/miniforge3/envs/robot-test/bin/python3`. No motion on import.

## Fast start in a new place

1. Check the site's instructions, empirical calibration prerequisite, notes, active arm and tool profile. Acquire just the intended arm, renew and maintain the lease. Check the D405 serial and hand-eye fit for that mount. Place the measured fit in NEW/handeye.json. The arm4 study used the unchanged bench-camera-accuracy/results/handeye.json. No fixed transform enters scoring. Check the stereo feed and server with `python3 paired.py NEW '[{"id":"probe","pairs":1}]'`. One pair took about 0.54 s for inference and transport here. The first survey through folding took about 19 minutes.
2. Take fresh fixed views using bench-camera-accuracy/scripts/study.py. Use wrist-camera-task-compare/survey.py for coarse hover planning. Check the empty gripper, go home and close it in free air. Use `python3 paired.py NEW STEPS.json --arm arm4 --dry-run` to preview tip waypoints, then omit the flag to run. STEPS is a list of objects. Use a fresh id each time. A view specifies id, tip in level mm, axis in the same basis, seconds, cams containing d405, and pairs set to 5. Use new positions from the current survey. Multiple landmarks can share the same burst. No previous motion request is a replay target.
3. Collect far and near bursts before disturbing a movable object. For a pre-touch view set surface_mm to the approximate height. Inspect below.png and the full image. Use a separate step with touch_mm and clear_mm to descend vertically and withdraw. The runner retains the arm's native contact settings. Inspect result.json and contacts.json, the lifted pose and the two camera streams. Run `python3 contact_review.py NEW ID` for a detected onset. A final number in seconds explicitly selects a manually reviewed onset in the recorded trace. A minimum alone does not establish contact. Compare the reference location with the intended patch and keep measured offsets explicit. Retreat clear, park via study.py, check fresh views, release and record the outcome.
4. In a new results directory make marks.json following [the example](results/marks.json). Each record gives touch id, XY displacement from the measured tip in level mm, then far and near burst ids and colour pixels. Run `python3 evaluate.py score NEW RESULTS`. Check marks.jpg in both imagers. `python3 evaluate.py report NEW RESULTS` regenerates the numeric tables from measurements.json without raw files. Run `python3 -m unittest test_accuracy`. For raw replay fetch the archived NEW folder if needed. The human interpretation and contact review belong in REPORT.md.

## What depends on this bench

The local D405 fit, tool geometry, rack pitch and orientation, table origin, marks, filenames and stereo server are site specific. The paired reader relies on the hub publishing colour, aligned native depth, IR1, IR2, then metadata by atomic replacement. Verify this order on a new broker. A fitted pinhole model is used for both imagers. Do not carry a fit across moved mounts.

## Hindsight

### 2026-12-16

* The camera publishes while inference runs. Read the native array and stereo pair in the same stable publication before calling the server. A later read would pair different frames. The left and colour pinholes differ by several pixels here. Use a single colour pick and map its ray into the left image.
* Light probes could shift sideways and show a load rise without a full stall. Record the images throughout descent, review the measured joints at onset, and use the actual tip. The cap slipped slightly on the table. Acquire both ranges first. The first mark probe drifted past the spot. Repeat on a stable surface using the measured drift.
* One process ended after a logged withdrawal. Check stop status, the receipt and fresh arm state and picture before continuing. Do not repeat an uncertain command. The default Python here lacked OpenCV. Use the hub environment above.
* A dense, stable answer on the clear face measured close to table height. Compare a solid web with a hole separately and use a second colour view for clear surfaces. This run did not qualify for grasp trials.
