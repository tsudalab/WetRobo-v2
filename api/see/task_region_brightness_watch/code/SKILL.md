---
name: watch-task-brightness
description: Monitor fresh task-region brightness and save an observation for visual review when sustained light returns; never dispatch motion from brightness alone.
---

Entry: `experiments/camera_near_flask/watch_brightness.py`. Requires this
workspace's `experiments/position_calibration/` capture helpers and the hub.

Choose a reviewed bright observation and a normalized upright-image task ROI
excluding windows or lamps. Pass the current hub, arm and camera explicitly.
The process samples every two seconds and requires median and 75th-percentile
luminance at least `--fraction` of the reference for `--stable-s` seconds.
Defaults0.65 and6 seconds are visibility hypotheses, not physical guarantees.

```bash
python experiments/camera_near_flask/watch_brightness.py --hub-root HUB \
  --arm ARM --camera CAMERA --reference BRIGHT_OBSERVATION \
  --box X0 Y0 X1 Y1 --output NEW_RUN
```

The monitor renews an existing own lease, performs no actuator commands and
aborts on changed joints/aperture or failed lease renewal. Never acquire with a
reset merely to start monitoring an arm near an uncertain supported object.
On exit0, inspect `ready_observation/upright.png` and `ready.json`, then recheck
current calibration, scene, lease and path before continuing the original task.
An expired/dead process is not background automation: restart explicitly from
fresh state. The process itself does not wake a terminated assistant turn.

## Evidence

2026-10-18 run09 rejected sustained dark samples with median1 and p75 1.
On2026-10-19, run10 measured median103.2258 and p75 118.2258, exceeding the
reference-relative thresholds80.44543 and101.52259 for6.068 seconds, then
saved a settled fresh observation. The arm did not move. Subsequent task
continuation found withdrawn calibration and insufficient visible anchors;
brightness success did not certify motion readiness or flask support.

## Fast start in a new place

Read the local camera/arm protocol; choose a bright reference and task ROI;
start the read-only monitor on an existing own lease; inspect its ready image;
run the site's normal manipulation-readiness checks. Setup time in a new
laboratory is unmeasured. Pixels, brightness distributions, dependencies and
camera display rotation depend on the site and must be reviewed there.
