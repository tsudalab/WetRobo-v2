# Three-stage composition, 2026-10-23

Entry: `carry/bring-culture-bottle-front/scripts/move_and_plan_grasp.py`.
Imports `plan_vertical_translation`, `move_reviewed`, then
`measure_and_plan_grasp`; the lower stages retain their standalone commands.
No planning, motion or measurement algorithms are copied into the composition.

Real run: `carry/bottle_inward/align55/result.json`.
Session: `carry/bottle_inward/measure-plan-session.json`.
Inputs: distance 0.025 m, lateral [-0.045, 0.006, -0.006] m, pointing change
-3 degrees, empty_free phase, cap53 points, tilts [85, 80], execute enabled.
These are this trial's reviewed corrections, not replay coordinates.

All three stages completed in 10.1772 seconds. Public Cartesian motion achieved
[-45.2, 18.4, 14.7] mm; residual 1.60 mm, axis error 0.4 degrees. The lower API's
`within_tolerance` was false and remains exposed as `goal_reached: false`.
Completed command does not mean exact target attainment. The next planner uses
fresh measurement and actual feedback, not an assumed attained pose.

Result includes all stage verdicts, lower reports, actual joint/pose feedback,
next candidate paths, and five image links. The operator's site path_check=false
remained effective; native torque, tracking, workspace and lease guards remained.

Images:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792691103728813208.png
http://100.64.0.1:8090/analysis/labowner/measurement-side-1792691104516334592.png

Earlier calls align53/54 returned translation_rejected without motion because
the public segment deadband predicted a terminal residual. Both subsequent
stages stayed not_run, rather than using stale output or retrying implicitly.

Validation: 14 tests passed across composition, existing measurement/planning
handoff and site policy. Tests cover candidate handoff, setup propagation,
rejected plans, interrupted motion, preview mode, camera failure after motion,
and measurement failure retaining actual movement evidence.

Physical limitation: the bottle stands safely inward, but this run did not grasp
or rotate it. Side projection alone previously appeared aligned while a close
was empty (ratio 0.0014). Full RealSense RGB revealed the depth miss. Side cap
depth and a reviewed two-camera cap ray estimate differ by about 44 mm; accepted
calibration was not changed. Inspect all three views before the next closure.
