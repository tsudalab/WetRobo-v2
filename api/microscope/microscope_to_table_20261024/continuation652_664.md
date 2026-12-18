# Relative approach and existing grasp orchestration, 2026-10-25

Reuse audit: find_api identified the workspace/shared move_and_plan_grasp and
point-tool-down. Read both; extended the existing workspace composition rather
than introducing another planner or controller. move_relative_landmarks imports
measure_scene.relative_point_delta and move_reviewed.move_capture_and_mark_event.
Runtime vertical and full orientation are read by existing public Arm APIs.
Absolute ray disagreements remain rejected in the evidence; relative correction
is a hypothesis, not a certified camera transform or contact measurement.

The existing TopGrasp.act_and_find now exposes its explicit continuation callback
through --continue-args. It invokes main(argv), never a shell or catalog text.
--find-api-query already imports hub.apis.search before the next action. Trials
656/659 ended observation/search with null continuation;660 exercised actual
review/search/close/capture/event. No new API duplicates that sequence.

113 robot-free tests passed across capture/landmark/movement and TopGrasp search
continuation tests, including real relative arithmetic with a different runtime
vertical and mocked hardware boundaries. Tests do not establish physical success.

## Physical evidence

- 654 current-relative hover: movement plus capture8.245919s, native residual
  1.405884mm, measured rotation error0.405669deg. No observed flask displacement.
- 655 approach:8.276426s, residual9.821935mm, rotation error4.52257deg.
- 657 correction:8.302334s, residual6.94191mm, rotation error2.360131deg.
  Those are approach timings, not full ten-second transfers.
- 658 did not dispatch closure: original contact images expired during separate
  face review. 659 completed observation only. No timestamps were refreshed or
  old judgments claimed as new measurements.
- 660 actually closed through the integrated API. Measured opening0.00142857,
  jaw width0mm, native 'closed on nothing'; flask remained on table in all views.
  marked missed_grasp through the integrated event handoff. No lift attempted.
  Approximate face parallelism/projected overlap did not prove contact depth.
- 661 public empty recovery reopened without translation; actual views retained
  supported flask. 662 requested20mm down preserving full orientation: no valid
  plan, no motion. Best candidate position residual0.589757mm, axis/rotation
  error4.908901deg, joint5 at model lower range -1.2rad.
- 663 tried a5deg upward pointing hypothesis with20mm jaw descent. Also no
  motion: joint_limit, solver_axis_residual, nominal_terminal_axis_residual.
  Initial CLI attempt used the wrong session schema and failed before action;
  corrected session contains a config object.
- 664 public bounds recovery from fresh observed empty hand: measured joint5
  moved from -1.2402 to -1.23068rad, reported recovered=false. No contact fault.
  End effector[.1919,-.1912,.8683]m and opening.9914 are archival measurements,
  never replay inputs. Target remains independently supported on the table.

Current accepted head/side calibration independent checks passed (0.72/1.46deg).
RealSense remains refused for robot-frame transformation; RGB review only.
No calibration, public guards, raw joint controls or profiles changed here.

## Continue

No active script or pending motion remains after664. Own lease is retained.
The small flask is on the table beside microscope; stage empty, gripper open.
Inspect fresh state and resolve current public-API reachability before another
closure. Current height/contact correspondence is unproven. The body remains
preferred when it fits, and approximate accepted face alignment should be kept.
No new successful grasp, placement, full ten-second leg or promotion is claimed.

Post-close evidence:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792869742478486340.png
Current image and full recovery measurements: body664_bounds/report.json and
body664_bounds/views/report.json. 660 full three-stage receipt:
body660_grasp/grasp-search-1792869682549544125.json.
