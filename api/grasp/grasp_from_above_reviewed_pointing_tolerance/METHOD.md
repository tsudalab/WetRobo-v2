# grasp_from_above_reviewed_pointing_tolerance

**Status: interrupted**

TopGrasp records pointing_tolerance_deg and reason, applies the same task tolerance after approach/refinement, before close and supported-cap turn. Independent image-bound per-finger/all-camera gates remain.

## Measured results

28 offline tests passed. Run08 reached1.95deg and3.70deg downward error. Bottle shifted then tipped during alignment; no closure/roll dispatched, stop_arm held empty open pose. Native load monitor fault=null. No successful grasp.

## Verdict

Tolerance propagation works but full physical top-grasp approach is not proven. Resolve trajectory/contact exemption and target stability; do not replay the failed cap-wide contact sweep.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): 28 offline tests passed including4.99/5.01degree closure boundary and occluded finger refusal at3.75degrees. Operator approved5degrees. Current physical approach pending; no object rotation certified.
- 2026-10-22 (labowner, verdict): Task acceptance is configurable independently of native actuator/workspace/lease guards and numerical planner2degree target.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/grasp-from-above`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/grasp/grasp-from-above/code/`.

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): Recorded task tolerance propagated through approach, close and supported cap turn; optional planning candidate within approved tolerance cone, plus independent all-view finger gate.
- 2026-10-22 (review, from a session): (grasp_from_above_reviewed_pointing_tolerance) tried: Run08 ended at 3.699° downward error and 2.38 mm residual; the bottle tipped during alignment, with no closure, rotation or native contact-load fault. Twenty-eight offline acceptance/contact tests passed. Use angular acceptance only alongside actual opposing-contact and target-stability review; software acceptance is not a grasp result.
