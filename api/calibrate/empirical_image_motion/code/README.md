# Position calibration audit, 2026-10-16

Later operator correction: treat actual hardware observations as the reference.
The subsequent `empirical01/summary.json` records a successful **local image-motion
correction**, with an independent 0.520 px prediction residual and a real
image-goal move ending 1.232 px from its marker. See
`skills/empirical-image-calibration/SKILL.md` for the reusable procedure and limits.
The earlier assertion below that an attached calibration target is necessary
was premature: it is an option for global metric calibration, not a requirement
for this demonstrated local image correction.

The remainder of this document describes the earlier CAD-fitting audit.

Outcome: **not registered**. This experiment did not establish an independently
validated camera-to-robot transform. No candidate may be used for reaching.
The flask on the microscope was not touched or transferred.

The operator requested position calibration and reported return to zero.
An own lease performed the hub's zero/home reset. A stale side camera broker
was recovered without moving the phone. All actuator commands used public hub
adapters with normal lease, torque, tracking and workspace guards.

## Measured results

| Method | Fitting evidence | Independent check | Conclusion |
|---|---|---|---|
| SAM arm surfaces + exact CAD ICP | Home medians 31.7/41.3 mm reduced to 2.47/1.98 mm | Separately fitted outward pose differs by 41.0 mm and 3.39 degrees | Surface residual alone is ambiguous |
| Tool silhouette, fixed measured mounting angle | Home IoU 0.752 | Outward IoU 0.660, p95 6 px; tool depth median 29.7 mm | Insufficient metric agreement |
| Paired open/closed finger silhouette, full camera pose | IoU 0.748; open/closed p95 2.0/5.79 px | Separate return pose IoU 0.633; p95 5/8 px | Does not meet the existing independent finger validation gate |
| Complete arm silhouette | Home IoU 0.823, p95 2.8 px | Outward IoU 0.758, p95 6 px; tool depth median 5.51 mm, forearm depth median 31.6 mm; finger-motion p95 12.38/11.85 px | Large arm masks hide tool mismatch |

The finger-motion candidate's original return validation was recomputed for the
full-arm candidate using the inherited output name; that derived report was
overwritten. The table preserves its measured result from the tool output; raw
records and the candidate remain available to recompute it. The script now uses
candidate-specific output names and refuses overwriting reports.

The native stationary mounting-angle measurement returned 40 degrees in both
positions at its 5-degree search resolution. The existing 42.104-degree profile
value was not changed. This is not a new precise mounting calibration.

## Actual motion

`outward01`: public +80 mm robot-x translation. Measured endpoint error about
0.7 mm. Both native path and articulated sweep checks passed without exclusions.
`return01`: public -80 mm robot-x translation, ending approximately 6.7 mm beyond
the requested endpoint. Guards did not trip. `return_video01` records the complete
return and final hold, including 152 frames and a post-cleanup image.
The two stationary open/close measurements ended with the gripper open.

End posture: flange [0.3002, 0.0396, 0.8268] m in this robot's frame, measured
2026-10-16; near home, **not zero and not a reusable target coordinate**.
The arm was held after motion. No camera calibration or anchor manifest was
modified; the hub's previous accepted tag-derived record is NOT independently
certified by this audit. Agreement with anchors derived from that same calibration
does not resolve the discrepancy.

## Reproduction and next step

Read runtime robot facts, the lease protocol, and the proven zero/home skill.
Use `capture_geometry.py` for fresh synchronized RGB-D and measured joint poses;
inspect and supply per-observation SAM selections to `segment_geometry.py`.
`fit_geometry.py`, `fit_tool_silhouette.py`, `fit_finger_motion.py`, and
`fit_arm_silhouette.py` are offline candidate generators/validators only.
`move_capture.py` performs a requested public Cartesian calibration displacement
only after fresh native and articulated path checks; no calibration is installed
by any of these tools. The capture/fit modules read the production CAD and mount
profile at runtime. Link grouping currently assumes this Piper model family.

A rigid visible calibration target on the tool, with independently established
geometry/offset, is the next concrete way to separate camera pose from model,
depth and segmentation errors. Its measurement should cover multiple positions
and orientations, with a held-out pose before registration. Do not repeat the
default camera calibrator while the named gripper detector selects the shoulder.

Dependencies reused from the workspace: `experiments/molmo_er_grasp/validate_pose.py`,
`experiments/flask_cycles/record_primitive.py`, and
`experiments/flask_grasp/calibrate_mount_run.py`. Raw finger-motion records are
archived under `finger_records/`; their JSON `data` paths refer to the original
workspace copies. Update that field to the archived NPZ when replaying elsewhere.
No robot replay certification is claimed or submitted.
