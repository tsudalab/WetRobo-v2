# post_motion_settling

**Status: superseded**

Measure actual post-hold encoder and image-feature settling; gate capture on stable feedback and fresh camera publications.

## Setup

Four empty-gripper public Cartesian translations with native and articulated path checks, each followed by 12 seconds of images and fresh joint reads. Saved per-frame host timestamps and RGB hashes; analyzed tool-feature optical flow against final three seconds. Local skill and calibrate/position_calibration/settling.py.

## Measured results

4 trials passed 0.5 px p95 visual and 0.0008 rad criteria. Initial 1-second gate selected online at 1.249/1.165 s in two held-out moves. Offline comparison of 0.25,0.5,0.75,1,1.5,2-second windows on four physical recordings: adopted 0.5-second stability window plus three publications selected at 0.663–0.747 s; subsequent visual p95 <=0.170 px, unchanged encoder readings. First available images already stable, so physical minimum unresolved. Camera interval ~0.251 s; timestamps are host publication, not exposure. Seven unit tests passed. Raw evidence settling01/, summary.json and plot preserved.

## Verdict

Use conditional capture, not an unverified fixed sleep. No universal optimal wait established; payload/liquid motion and new orientations/cameras require validation. Shortened policy validated by offline replay of recorded physical moves and a live stationary capture; not new online motion trials. Arm parked at zero. No camera transform changed.

Tried by labowner on 2026-10-16; last updated by labowner 2026-10-16.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/position_calibration`; left behind: current01/capture.npz, current01/masks.npz, current01/overlay.png, current01/raw.png, current01/sam_overlay.png, empirical01/base/frame.npz, empirical01/base/raw.png, empirical01/base/upright.png, empirical01/image_goal01/move/after.png, empirical01/image_goal01/move/before.png, empirical01/image_goal01/move/sweep/articulated-sweep-1792135333366179369.npz, empirical01/image_goal01/pose/frame.npz, empirical01/image_goal01/pose/raw.png, empirical01/image_goal01/pose/upright.png, empirical01/image_goal_check/tracking-1.png, empirical01/image_goal_check/tracking-2.png, empirical01/image_goal_check/tracking-3.png, empirical01/image_goal_check/tracking-4.png, empirical01/image_goal_check/tracking-5.png, empirical01/image_goal_result.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 44 in `api/calibrate/empirical_image_motion/code/`, 37 in `api/calibrate/position_calibration_sam_cad/code/`.

## Update notes (from the weekly refresh)

- 2026-10-16 (operator): Superseded for calibration on 2026-10-16: the camera transform is written only by the hub's measured calibration (calibrate_camera from the zero pose, rotation fixed by the table normal, judged by table-normal and base-face checks; policy #141). This record stays for its measurements (settling time, image-motion tracking) but is not a way to calibrate or to 'correct' the transform.
- 2026-10-16 (review, from a session): (post_motion_settling) in_use: Four empty-gripper moves were recorded for 12 seconds each, comparing waits from 0.25 to 2 seconds. A 0.5-second joint-stability interval plus at least three new frames yielded accepted images 0.66–0.75 seconds after stopping; subsequent motion was within 0.17 pixels for 95% of tracked points, with no observed benefit from longer waits. Use the measured settling gate for the tested empty-gripper conditions; validate it separately with a held payload. PC publication timestamps do not establish exposure time. Use instead: Replace a fixed sleep or latest-frame read with continuous joint-s
