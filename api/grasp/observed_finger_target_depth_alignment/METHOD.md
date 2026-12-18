# observed-finger-target-depth-alignment

**Status: interrupted**

Compare native target depth cells and separately reviewed opaque finger surfaces in camera coordinates before calculating a public Cartesian approach. Entry: audit_jaw_target_depth.py and plan_observed_depth_alignment.py.

## Measured results

First80mm approach predicted midpoint0.834014m; after jaw-preserving pointing, measured0.836426m. Second approach predicted0.905433m, observed0.950928m; stationary repeat0.947998m.40mm correction predicted0.910318m, observed0.885132m: left patch changed-133.3mm and right+7.57mm despite ~36mm Cartesian travel. RGB patches inspected; actual surface/jaw inference not reproducible. Camera transform unchanged. No closure or lift; source flask remains on table. Stage-contact timing not tested.

## Verdict

Do not promote to a successful grasp/depth-control skill. Operator criterion is correct but current finger-surface depth estimation and centre correspondence remain unverified. Require independent jaw-depth validation or improved registered RGB-D surface evidence before closure. Empty gripper retreated49mm; parking underway.

## Earlier results and verdicts

- 2026-10-18 (labowner, results): Cap-region depth median1.02295m; observed finger-surface midpoint0.77222m versus model jaw0.83115m. Cap hover corrected from observed surfaces exceeds workspace. Body support/silhouette hypothesis0.91704m permits first80mm approach; predicted midpoint0.83401m. Move executed under guards,1.88mm FK goal residual. Post-move far-finger depth mixed background, so prediction verification unresolved; no close.
- 2026-10-18 (labowner, verdict): Operator's depth criterion implemented as a read-only planner and explicit measurement review. Not a proven grasp skill. Same pointing did not preserve visible finger separation; need visible patches and post-move depth validation before advancing.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/observed_depth_grasp`).

## Update notes (from the weekly refresh)

- 2026-10-18 (labowner): what (as this caller put it): Native RGB-D target-cell overlay and separate finger-surface midpoint estimate, followed by a bounded public Cartesian camera-depth approach. Scripts audit_jaw_target_depth.py and plan_observed_depth_alignment.py; no calibration/profile changes.
- 2026-10-18 (review, from a session): (observed-finger-target-depth-alignment) tried: One comparison gave approximately 0.836 m measured versus 0.834 m predicted; the next gave 0.951 m versus 0.905 m. Stationary remeasurement varied by about 3 mm, and a later correction changed one finger's depth by about 13 cm while the other barely changed. Not validated for approach correction because sampled surface identity was inconsistent with robot motion. Use instead: Audit RGB-D pairing and verify that both depth samples track the intended finger surfaces before computing further corrections..
