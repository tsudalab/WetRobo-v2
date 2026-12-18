# continuous_tool_roll_20261023

**Status: in_use**

Public Arm.roll_tool_continuous plus run_trial capture/review/rotate/capture API. Entry: move/reach-tool-angle/scripts/reviewed_trial.py; native executor rollout/right_joint_motion.py. Registered isolated joint6 trajectory preserves native torque/tracking/workspace/lease/no-response checks and rejects unreviewed geometry.

## Setup

Explicit operator authorization enabled arm1 q6 persistently with audited conservative command bounds. Own lease; empty open gripper at normal home, side/head calibration physical checks 0.30/0.82 deg pass; head depth sweep and all-three-camera visual review. Fixed-pose policy preserves enabled wrist due unresolved positive plateau; no loaded bottle trial.

## Measured results

forward45 +44.602 deg, reverse45b -44.236 deg, each one 5 s /150-command trajectory; measured sample spans4.965/4.966 s, maxgaps38.45/36.77 ms; other5 joints unchanged. Wrist peak0.205/0.211 Nm, maxtracking0.0590/0.0640 rad. FullAPI14.263/13.806 s. Positive30 request near q6=-0.94 stalled and tripped native0.30rad tracking; source logs retained. 98 tests+5subtests pass. Park retained wrist-1.95541 and folded otherjoints nearzero with0.0546rad worstresidual, reachedfalse; lease released.

## Verdict

Use continuous API for reviewed bounded empty-hand strokes and returned measured timing. No proof of physical full range, continuous360 or loaded cap loop. Directional plateau must be diagnosed, never automatically retried or treated as proven hard stop. New combinedAPI used on three actual trials. Promotion20261023-labowner-78fcbd pending.

Tried by labowner on 2026-10-23; last updated by labowner 2026-10-23.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/reach-tool-angle`).

## Update notes (from the weekly refresh)

- 2026-10-23 (review, from a session): (continuous_tool_roll_20261023) tried: Two clean trajectories measured +44.602° and -44.236°, each using 150 commands over 5 s; total API time was 13.806–14.263 s. The other five joint readings were unchanged and wrist torque stayed at or below 0.211 Nm. A positive plateau near q6=-0.94 rad reproduced a native tracking stop. Registered command span was 240°, so one 360° command was outside that span. Ninety-eight tests plus five subtests passed; commit c3561d9db. Use within the demonstrated free region and registered command bounds; neither a full revolution nor a loaded bottle loop was verified.
