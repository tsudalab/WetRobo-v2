# closed-grip-support-arrival-timing-verification

**Status: interrupted**

Entry: contact/contact_timing_verification/contact_timing.py::evaluate_contact_timing; body_contact.py records pre-action wall/monotonic clocks before guarded native descent. Requested physical comparison of predicted stage arrival and measured load onset with grip closed.

## Setup

2026-10-18 bright side camera only, current accepted native camera calibration and own arm1 lease. Runtime geometry/public guarded Cartesian and pointing APIs. Full run: microscope/microscope_stack/run10_contact_timing. Packaged adapters depend on the workspace's existing calibrate/position_calibration and hub modules.

## Measured results

Local visual map rank3; held-out error0.323px and actual image goal error1.895px. Source approach: downward grip then jaw-preserving25-degree tilt exposed both fingers. Final native20mm source descent stopped after1.376mm measured (5.044mm last-sent command). Joint3 load delta+0.555Nm, joint3 remained stationary while commanded shift0.01172rad; load relaxed after hold. No closure, verified grasp, stage contact experiment or release. Four offline timing tests pass.

## Verdict

Physical stage test incomplete because source-contact identity versus directional actuator/friction response remained unresolved. Preserve guards; establish a real lift before stage timing verification. Load onset alone is not support. Keep expected interval predeclared; never retrofit it to an observed load.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/contact_timing_verification`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/microscope/metric_support_envelope_review/code/`.

## Update notes (from the weekly refresh)

- 2026-10-18 (review, from a session): (closed-grip-support-arrival-timing-verification) interrupted: The requested physical verification was not completed: regrasp descent stopped after approximately 1.4 mm, and contact could not be separated from joint startup behavior. The operator's release criterion remains applicable, but this session supplies no successful bench validation. Use instead: Resolve grasp and motion-response uncertainty before resuming the support-arrival trial..
