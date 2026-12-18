# reviewed-motion-import-orchestration

**Status: tried**

Entry cap/cap_rotation/reviewed_vertical_move.py::reviewed_vertical_move now calls existing capture_views, plan_vertical_translation and move_reviewed functions through imports instead of starting three Python processes. No lower algorithm, native guard or capture gate removed.

## Setup

entry: cap/cap_rotation/reviewed_vertical_move.py; function reviewed_vertical_move(..., waypoint_deltas=..., previous_event_output=..., previous_event_review=...). Docs MOVE_AND_CAPTURE.md; tests test_capture_waypoint_move.py. Runtime arm state is reread by lower planner after capture; no run pose inherited.

## Measured results

2026-10-25 body612_observe_measure executed on actual current flask scene: search, three-camera capture, no-new-event image review, named head point measurement; captured/measured frame_s both1792862460.4833736, measurement0.367s, whole call43.756s including agent review. 91 related arm-free new/regression tests passed. Body12mm is a hypothesis; cap sample gave table-like0.5mm height, not verified cap geometry. Separate body611 empty hover completed in10.798s; body grasp and ten-second transfer still unachieved.

## Verdict

Use --observe-only for subsequent capture→measure preparation; no manual separate chain. Current-pixel selection is agent review, not automatic recognition. No promotion requested before successful physical transfer trial.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): Commit22daf1c1f;63 robot-free tests pass. Actual connected plan-only import_preview228:status planned,motion_commanded false,total2.451397s,capture1.780861s,plan.239864s,move preflight.231413s. Prior actual hover217 movement orchestration14.109s included motion, so totals are not a matched timing comparison.
- 2026-10-24 (labowner, verdict): Physical execution and timing validation pending restored lighting. Do not promote this optimization from offline tests or plan-only result. Next authorized motion must retain fresh visual review and all lower guards.
- 2026-10-25 (labowner, results): 88 offline orchestration/lower regression tests passed. Point468 real search/capture/withdraw+down-pointing:1.678mm,12.059s total. Withdraw478 real prior-event review→capture→current-relative empty withdrawal:2.809mm,11.553s total,9.187s lower move/capture. Three images verify empty fingers clear above supported flask. Actual underlying event-only resume never replayed prior motion. Separate grasp trial close476 failed empty0.0014; lift463 also failed. These remain failures.
- 2026-10-25 (labowner, verdict): Use the composed entry for next attempts. Successful physical withdrawal evidence supports this orchestration only; no verified grasp, ten-second flask transfer, or cross-bench speed claim. Current continuation478.md records failed depth interpretations and partial roll55.756/69deg near q6-0.935.

Tried by labowner on 2026-10-24; last updated by labowner 2026-10-25.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/cap_rotation`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 4261 in `api/move/reviewed_move_and_find_api/code/`, 9 in `api/cap/fitted_reviewed_move_and_capture/code/`, 6 in `api/move/reviewed-vertical-move/code/`, 1 in `api/cap/reviewed_payload_roll/code/`, 153 in `api/cap/culture_bottle_top_cap_rotation_practice/code/`, 88 in `api/move/measured_tool_angle_goal_api/code/`, 66 in `api/carry/deterministic_object_transfer_workflow/code/`, 239 in `api/cap/cap_rotation/code/`, 2 in `api/see/multiview_body_direction_review/code/`.

## Update notes (from the weekly refresh)

- 2026-10-24 (review, from a session): (reviewed-motion-import-orchestration) tried: Commit 22daf1c1f passed 63 tests and a connected plan-only preflight completed in 2.451 s. The historical 14.109 s comparison included actual movement, so no matched physical speedup was established. No promotion was requested. Evaluate with matched physical trials after visibility returns; plan-only timing cannot substantiate transfer latency.
- 2026-10-24 (labowner): what (as this caller put it): Existing reviewed_vertical_move extended with imported search/current multicamera capture, current-relative public waypoint motion, and actual prior-event review handoff. No lower camera/controller/event code copied.
- 2026-10-25 (labowner): what (as this caller put it): Existing reviewed_vertical_move now exposes capture_and_measure / --observe-only: import capture_and_mark_event for current cameras/search/event review, then measure_scene on the exact retained RGB-D exposure. measure_scene imports the existing face_plane frame loader. Existing motion entrypoints remain independent.
