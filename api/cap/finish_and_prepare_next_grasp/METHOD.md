# finish_and_prepare_next_grasp

**Status: in_use**

Entry cap/cap_rotation/finish_and_prepare_next.py::advance composes grasp_turn_cycle empty completion with find_and_prepare_grasp; session policy/reference, inferred measured turn/release receipts, one durable result with decisions/timings/images and explicit actual-review boundaries.

## Setup

Existing public hub guarded motion, multiview, actual robot-part finding, existing composed cycle/preparation APIs. Runtime config instead of embedded bench coordinates. No physical replay after unresolved dispatch.

## Measured results

Commit f0aea5451; 8 focused tests and promotion tests pass. Live speed360/transition8 attached combined7 and next8, refreshed masks, executed empty reset64.588s, returned subsequent pre-motion approach refusal8.039mm clearance vs10mm task margin with1.452mm sampling allowance. Reset not credited to bottle. Promotion20261022-labowner-a4fc18 requested. Subsequent separate5mm approach succeeded; full rotation task still underway.

## Verdict

Use for next cycle-to-preparation transition. Handoff and refusal propagation verified; no claim of completed full-cycle speedup or threaded lid opening.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/composed_grasp_cycle`).

## Update notes (from the weekly refresh)

- 2026-10-23 (review, from a session): (finish_and_prepare_next_grasp) in_use: Eight tests passed and transition8 physically used the composition. Reset took 64.588 s; approach then refused before motion at 8.039 mm versus a 10 mm margin with 1.452 mm sampling allowance. A separately reviewed 5 mm approach succeeded without replaying the reset, taking 31.990 s with fresh predicted clearance of 10.954 mm. Commit f0aea5451; promotion requested. Use for phase handoffs that must retain completed work, child refusals, timing and image evidence; invocation alone does not establish the overall rotation objective.
