# reviewed_fixture_reference_fast_return

**Status: tried**

Extend existing reach-reviewed-fixture-pose with register_fixture_success -> current snapshot + existing template audit -> one native Cartesian move/capture/event API or fresh reconstruction fallback. Public reviewed_vertical_move.approach_fixture(reference=...) composes it. Native Arm.plan_path/move_path gain optional tool_rotations using existing rotation IK. No saved joint commands or new controller guard.

## Setup

Local empty-hand references bind actual success review and measured endpoints, executed-plan Cartesian interior hypotheses, upright support/overhead patches, arm profile/site/camera records and aperture. Transfer code; register a new local success at each bench. Existing shared APIs were searched before extension. Source commit 0a925579; incremental native patch included. No robot motion or lease acquired for this implementation task.

## Measured results

201 targeted robot-free tests passed; actual accepted placement03/centre04_entry registered through the new API. Final live current-state snapshot/comparison/native 18-knot plan in fast_reference01/live-plan-v3 completed in 6.3465 s with route=reuse, plan valid, motion_commanded=false. Six patches across side/RealSense shifted 0 px, scores 0.96653–0.99444. Earlier two-knot prototype took 3.2585 s; final retains original route shape. Site native path_check=off remained skipped, not checked. Portable archive 38 files, no missing references, checksum verification succeeded.

## Verdict

Registration + fresh imagery + current-state planning composition works. One dispatch and failure/fallback semantics tested offline; actual fast-return execution and other-robot execution remain unqualified. No promotion requested for these unexecuted branches.

Tried by labowner on 2026-10-29; last updated by labowner 2026-10-29.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/reach-reviewed-fixture-pose`).

## Update notes (from the weekly refresh)

- 2026-10-29 (review, from a session): (reviewed_fixture_reference_fast_return) tried: Live comparison of six side/RealSense regions found 0 px shifts and similarities of 0.96653–0.99444; comparison plus a valid 18-point native plan took 6.3465 s. There were 201 relevant test passes, 83 after package extraction, and 109 at promotion. motion_commanded=false; site path checking was skipped. Shared adoption occurred at commit 01a9261e1b7852fa4c794a46ba39e5d75d4ea310, but the new execution route and other robots remain physically unverified. Use for reference registration and current-scene planning; do not report its planning time as transfer time or shared adoption as physic
