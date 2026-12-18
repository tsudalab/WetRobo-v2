# empty-jaw-relief

**Status: in_use**

Entry move/empty_jaw_relief/plan.py: runtime fixed-jaw pointing candidate search, followed by existing public reviewed Cartesian move; empty tool only.

## Measured results

First run11 relief5 moved actualq5 1.20150 to1.15947rad inside existing1.2bound, flange1.07mm. Second relief6 diagonal5degree candidate improved measured down12.148 to9.806deg while retaining joint room; flange residual0.45mm. All3actual images reviewed open tool above independently supported unchanged bottle. No native faults.

## Verdict

Diagonal candidate can improve down direction without driving q5 into boundary; pure-down solution may end exactly at bound and actual friction overshoot can block next roll. Select actual valid interior candidate and verify measured result, not model alone.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): run11 empty_relief5 candidate6 lateral3deg selected. Measured q5 moved1.20150 to1.15947rad inside unchanged1.2rad boundary, flange residual1.07mm; all3post images show open tool and independently standing unchanged bottle. Native and articulated checks passed at reviewed8mm buffer after inspecting target-cap rim. No native faults.
- 2026-10-22 (labowner, verdict): Small local recovery worked without retreat or limit changes. Pure-down correction had left q5 at boundary; choose actual interior room and verify measured outcome.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/empty_jaw_relief`).

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): Entry move/empty_jaw_relief/plan.py:12 runtime fixed-jaw pointing candidates with numerical joint room and requested down error; execute selected plan only through existing guarded public Cartesian adapter.
