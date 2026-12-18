# grip-cap-from-above

**Status: tried**

Extended existing grip-cap-from-above with optional image review callbacks, camera-height recovery using fresh stereo cap centroid and measured orientation, and phased hold_return runner. entry=cap/grip-cap-from-above/grip_cap.py::grip_camera_height

## Measured results

Arm4 touch-first attempt tilted rack tube undetected (touched=false, descent32.22mm). Fresh SAM3 front+side ray gap1.0mm. Camera-height recovery held cap39.4mm, holding_something=true; EE rise28.026mm, hold>=2s; returned and released in original rack hole. Nominal task width30–36mm not met. Twelve tests passed. Run cap/grip-cap-from-above/hold_left_20261208_codex/retry02.

## Verdict

Verified supervised cap lift and return, partial benchmark due39.4mm width. Do not treat missed touch as no tube contact. Timed close failed before dispatch for missing load profile; ordinary public close worked. No Slack post.

Tried by labowner on 2026-12-08; last updated by labowner 2026-12-08.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/cap/grip-cap-from-above`; left behind: hold_left_20261208_codex/front-selection.jpg, hold_left_20261208_codex/hover/module2/frame.npz, hold_left_20261208_codex/hover/module2/raw.png, hold_left_20261208_codex/hover/module2-raw.png, hold_left_20261208_codex/hover/snapshot-1796694860414745580-module2.png, hold_left_20261208_codex/retry02/front-selection.jpg, hold_left_20261208_codex/retry02/side-selection.jpg, hold_left_20261208_codex/side-selection.jpg).
