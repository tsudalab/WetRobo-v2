# measured_tool_angle_goal_api

**Status: in_use**

Arm.roll_tool_by(angle_deg, camera, ...) fixes a signed unwrapped target from measured feedback and corrects ordinary underreach internally, returning reached/achieved/remaining; exceptions retain a measured failure receipt. Entry: hub.motion.Arm.roll_tool_by; implementation hub.tool_roll.roll_tool_by.

## Setup

move/angle_target_api/run_20261021/{qualification_head,goal30,goal_before,goal_after}; microscope/microscope_stack/qualified_roll.py --goal-api; registered camera head; own lease.

## Measured results

2026-10-21: one Arm.roll_tool_by(30,camera='head',segment_duration_s=3,timeout_s=120) reached29.936999deg, remaining0.063001deg, settled=true, four internal segments,45.593s receipt elapsed, no failed criteria or separate endpoint-correction pass. Other five joints and aperture unchanged. Fresh head/RealSense before-after images confirm real empty-gripper roll. Preliminary+.05rad qualification measured+.044314rad; profiles restored. Two RealSense preflights refused before motion; incorrect microscope-as-gripper recognition corrected with native label but near-edge depth remained unresolved. Side masks broad; head correct masks and separated fixtures reviewed before choosing it.

## Verdict

Small-angle empty-hand API physically verified once. Continuous360deg/5s, loaded cap turning, permanent q6 enablement and pose-independent repeatability remain unverified. No native guard/margin/calibration changes or home-pose sweep waiver used.

## Earlier results and verdicts

- 2026-10-21 (labowner, results): 107 mocked tests passed in 1.74 s (64 new-package regression/goal cases and 43 original roll tests). Covers signed 80% response convergence, full-turn accounting, range/disabled-joint refusal before motion, no guard retries, partial progress, timeout, unexpected vision/driver errors, post-hold angle drift and unsettled/failed hold. Compile checks and skill validation passed. No physical motion. Installed hub commit 51666bb; workspace package/skill commit b420903c7. Tests and review patch: experi
- 2026-10-21 (labowner, verdict): Implemented and available for newly imported hub.motion.Arm. Software behavior verified; physical angular accuracy, full travel, loaded cap rotation and continuous five-second 360-degree trajectory remain unverified. timeout_s is a no-new-segment deadline, not cancellation of an active guarded segment; segment_duration_s is per segment. Use own lease and current runtime capability/scene before physical operation.
- 2026-10-21 (labowner, setup): Software-only implementation requested by labowner, 2026-10-20. Reuses existing guarded roll executor and complete geometry sweep; no actuator enablement or profile changes. Capability, registered range, torque, tracking, segment, workspace and lease guards remain. Existing 180-degree input cap extended to at most 360 within registered range; full turn must be accumulated rather than reduced modulo 360. User timing requirement of continuous five-second travel is not implemented by this segmented A

Tried by labowner on 2026-10-20; last updated by labowner 2026-10-21.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/angle_target_api`; left behind: run_20261021/before/head-raw.png, run_20261021/before/realsense-raw.png, run_20261021/before/side-raw.png, run_20261021/before/views-head-1792587249556421054.png, run_20261021/before/views-realsense-1792587249728546099.png, run_20261021/before/views-side-1792587249419657588.png, run_20261021/goal_after/head-raw.png, run_20261021/goal_after/realsense-raw.png, run_20261021/goal_after/views-head-1792587684344285534.png, run_20261021/goal_after/views-realsense-1792587684470451849.png, run_20261021/goal_before/head-raw.png, run_20261021/goal_before/realsense-raw.png, run_20261021/goal_before/views-head-1792587593887703501.png, run_20261021/goal_before/views-realsense-1792587594068082681.png, run_20261021/head_before/head-raw.png, run_20261021/head_before/realsense-raw.png, run_20261021/head_before/views-head-1792587565093787240.png, run_20261021/head_before/views-realsense-1792587565218286584.png, run_20261021/park/after.png, run_20261021/park/before.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-10-20 (review, from a session): (measured_tool_angle_goal_api) tried: 107 mock tests passed, including convergence with 80% motion response, reverse rotation, accumulated 360° goals, fault stops, and final-hold drift. Completion requires settled error within 0.5°; no physical test was performed. Available for goal-directed rotation with existing guards; it does not establish physical full-turn capability or uninterrupted 360° motion in five seconds.
- 2026-10-21 (review, from a session): (measured_tool_angle_goal_api) interrupted: State and calibration queries initially failed because an SO-101 example profile overwrote the real arm1 registration. The agent reported restoring Piper state access, but the operator requested arm release for camera maintenance before any angular-arrival result was reported. This session provides no hardware validation of angular-goal accuracy or completion.
- 2026-10-21 (labowner): what (as this caller put it): Public relative roll angle goal with encoder feedback and post-hold endpoint verification; physical empty-hand test through existing qualified temporary roll registration.
- 2026-10-22 (review, from a session): (measured_tool_angle_goal_api) in_use: An empty-gripper roll_tool_by(30) reached 29.936999 degrees, residual 0.063001 degrees, in 4 segments and 45.593 s; other joints and aperture were unchanged, with rotation visible in fresh images. A negative 45-degree trial reached -44.158 degrees in 9 segments and 97.43 s, then stopped for insufficient correction progress. The positive trial's software checks passed 67 tests. Use for qualified, measured angle goals within supported bounds. These trials establish neither loaded cap rotation nor physical full-turn travel. Use instead: For a timed continuous revolution, a supported conti
- 2026-10-22 (review, from a session): (measured_tool_angle_goal_api) in_use: A requested +15° turn achieved +6.91° with visible bottle co-rotation, then stopped on precision predicates: held-joint drift 0.010035634 rad, orientation inconsistency 0.585426°, and estimated jaw shift 2.160862 mm. No torque, tracking, workspace or lease fault was reported. Use the actual predicate and measured progress to distinguish partial rotation from overload; preserve drift measurements and review contact before continuation.
