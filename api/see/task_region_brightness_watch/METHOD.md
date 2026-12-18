# task_region_brightness_watch

**Status: in_use**

Reusable read-only Python monitor of fresh camera luminance in a reviewed normalized task ROI; relative bright-reference median and p75 thresholds sustained six seconds, then save settled observation for visual review. Existing own lease renewed; no motion or reset.

## Measured results

run09 monitored dark scene median1,p75 1. Log ended1792322715; was no longer running on2026-10-19 continuation. run10 restarted after own lease acquired reset=false, observed median103.2258,p75 118.2258 and6.068seconds sustained pass; saved fresh ready_observation frame1792364238.6919. Brightness gate succeeded. Manipulation remains blocked by side calibration withdrawn on physical base-face check; native tag calibration found0/10 valid3-anchor poses.

## Verdict

Use as brightness gate only; successful light detection never bypasses calibration or physical support checks.

## Earlier results and verdicts

- 2026-10-19 (labowner, results): Entry microscope/camera_near_flask/watch_brightness.py. run09/brightness_watch: bright reference median123.7622 and p75 156.1886 (8-bit weighted RGB). Hypothesis thresholds65%: median80.44543,p75 101.52259. Live dark samples median1,p75 1 correctly remain waiting. Reads every2 seconds. Unexpected arm/aperture changes or lost lease abort. Bright transition not yet tested.
- 2026-10-19 (labowner, verdict): Monitoring active; brightness is only a gate to fresh visual review, not motion or support certification.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-19.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/camera_near_flask/brightness_method`).

## Update notes (from the weekly refresh)

- 2026-10-19 (labowner): what (as this caller put it): Read-only brightness monitor: reviewed task ROI, fresh frames, median/p75 at least65% of bright reference for six seconds, then settled capture and visual review; no actuation.
- 2026-10-19 (review, from a session): (task_region_brightness_watch) tried: Sampling ran every 2 seconds with a recovery condition of at least 65% of the bright reference for 6 seconds. Brightness remained about 1 on a 0–255 scale against a threshold near 80 for over 100 minutes; recovery was subsequently confirmed, but invalid calibration still prevented motion. Use to detect lighting recovery during a pause; separately recheck calibration and scene state before resuming motion.
