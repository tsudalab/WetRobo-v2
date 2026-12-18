# public_downward_tool_api

**Status: in_use**

Shared Arm.down_axis(), Arm.point_down(), and Arm.move_to_down(xyz) helpers using runtime registered vertical and existing guarded public Cartesian movement.

## Measured results

Installed additive wrappers in shared hub/motion.py on 2026-10-17. 24 behavioral tests passed against prepared source and 24 against installed shared source; actual-import smoke confirms all three are discovered by the generated API documentation. Invalid vertical refuses before hardware state reads; flange target/options/native exceptions and failed-result fields are preserved. No RPC construction, hardware motion, profile changes, drive enablement or guard changes during installation. Baseline and deployed hashes, patch and smoke evidence in move/tool_down_api. Underlying pre-existing tool-axis approach in run05 measured 0.4 deg pointing error; wrappers have not had physical replay. Operator attributed run05 failure to fingers hitting the flask body; see knowledge entry163.

## Verdict

Available to all members through fresh shared hub imports; read packaged SKILL.md for flange-vs-jaw semantics and separate axial-roll capability. Software validation only, not successful body-grasp or stacking certification.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/tool_down_api`).

## Update notes (from the weekly refresh)

- 2026-10-18 (review, from a session): (public_downward_tool_api) in_use: The shared API and its generated API listing were verified with 24 passing tests without hardware motion during packaging; a subsequent physical approach reached the downward orientation with approximately 0.8° error. Use for downward tool pointing; determine the finger-closing direction and bilateral target contact separately.
- 2026-10-22 (review, from a session): (public_downward_tool_api) tried: Shared implementation in hub commit 92792b56 passed 61 tests. An actual approach retained 3.877 degrees downward error and 5.77 mm position residual; a subsequent approach planned at 1.363 degrees measured 3.753 degrees and 6.36 mm. Neither met the retained 2-degree final criterion. Use when axial orientation is unconstrained, but verify the physical axis and contact geometry after execution; solver feasibility did not establish acceptable final alignment.
