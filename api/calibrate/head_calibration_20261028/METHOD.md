# head_calibration_20261028

**Status: interrupted**

User-authorized standard hub head calibration, all16 poses collected; existing review_calibration_marks/refine_marks used on saved images, then native --marks fitting.

## Setup

Native run /home/user/src/google/wetrobo-hub/state/calibration_runs/20261028-004941; marks/review/fit outputs move/level_jaw_api/head_marks_review01. No calibration thresholds changed.

## Measured results

Native image fit failed (20.6mm automatic, 25.3mm reviewed). Oct24/Oct28 first flange moves 39.27/39.70mm both give34px image motion; marked depth travel40.60/83.30mm and initial depths0.83057/1.28906m at different fixed gripper marks. Current raw depth median1.33008m; head-only reconnect resumed frames but subsequent median1.31836m. Some metadata reads0.071–0.072m disagreed with archived array; cause unknown. No arm motion during audit; flask still supported on stage.

## Verdict

Head remains refused. Independent approximate head-to-table distance requested; sensor/stream cause unconfirmed. Do not install failed fit or infer depth correction. Original removal/cycle unfinished.

## Earlier results and verdicts

- 2026-10-28 (labowner, results): Native call timed out at300s but collection continued, completed run20261028-004941. Automatic wrist-side patch fit RMS20.6mm,depth58.6mm,tabletilt6.51deg failed. Reviewed finger-base patch at first445,416 consistently tracked16images; native fit RMS25.3mm,depth53.9mm,tabletilt11.24deg failed. Temporary reuse of native constrained_fit as initialization gave RMS25.1mm,depth54mm,tilt11.23deg; no improvement, exact source change reverted and cmp verified. No candidate installed. Current head remain
- 2026-10-28 (labowner, verdict): Head calibration unresolved; do not use head transform or bypass acceptance. Microscope removal pending because cap depth and accepted side/RealSense triangulation also differ~62mm. Need diagnose recorded camera/motion/depth correspondence before further grasp.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.

## Update notes (from the weekly refresh)

- 2026-10-28 (labowner): what (as this caller put it): Authorized native 16-pose head recalibration, mark review, archived depth comparison, and existing camera-only reconnect.
- 2026-10-28 (review, from a session): (head_calibration_20261028) tried: Initial head table check failed at 16.23°. A 16-pose native run produced 20.6 mm automatic-fit RMS, 25.3 mm reviewed finger-base-fit RMS and 11.24° table tilt; a constrained-initializer trial gave 25.1 mm and was reverted. Further automatic runs reported image RMS 21.1 and 18.8 mm; the latest candidate had depth RMS 41.2 mm and table tilt 21.2°. PC-side reconnect resumed frames but did not resolve depth inconsistency. No candidate transform was installed. Keep the head camera out of metric localization until native calibration passes; reconnecting a live stream alone did not repair the
- 2026-10-28 (review, from a session): (head_calibration_20261028) rejected: Collected 16 poses despite a five-minute RPC timeout; corrected landmarks and an initialization trial still yielded approximately 25 mm image error and 11° table-direction error. Registration remained refused and the initialization change was reverted. Retain as a failed calibration record; do not use its candidate transform for localization. Use instead: Hub-standard calibration with independently passing checks; use currently accepted camera references only within their verified coverage..
