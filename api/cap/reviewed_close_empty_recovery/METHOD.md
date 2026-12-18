# reviewed-close-empty-recovery

**Status: in_use**

Existing grasp_turn_cycle.close_and_prepare_recovery imports TopGrasp.close_with_evidence and recover_empty_close.recover; measured empty closure returns actual review evidence, then reviewed recovery; no copied lower algorithms.

## Setup

entry cap/cap_rotation/grasp_turn_cycle.py::close_and_prepare_recovery; commit2dd30279d; docs CLOSE_RECOVERY.md; runtime state/config, no pose replay.

## Measured results

Hardware resume32-combined measured empty0.0014, all3 actual review, opened0.9714 and completed40mm compensated retreat. fast-combined20/22 also exercised branch. New grasp/full rotation not achieved by these runs.148 tests passed1skipped; followup21 composition tests pass after config mismatch guard.

## Verdict

Use for next reviewed closures and empty recovery. Does not certify grasp from aperture alone; nonempty still requires actual attachment review.

Tried by labowner on 2026-10-23; last updated by labowner 2026-10-23.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/supported-cap-loop/scripts`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 3 in `api/cap/supported-cap-loop/code/`.
