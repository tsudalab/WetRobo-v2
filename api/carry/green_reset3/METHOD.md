# green_reset3

**Status: interrupted**

Reuse green_reset2 near-rim grasp, measured same-hand righting, fresh rack grid and reviewed tip placement for arm3-only microtube reset.

## Setup

arm3 only, green5x16 rack, targetrows2–4 columns6–13. Current hub APIs; all new files in carry/right-bottle-from-reviewed-cap/green_reset3.

## Measured results

No final upright placement. Body grasps at8.4–9.7 mm and lifts worked. A near-zero0.2 mm closure actually retained a rim/hinge snag; it was righted and released, briefly appeared upright, then toppled during parking. Later8.9 mm rack-top grasp lifted140 mm but tube remained lengthwise in hand. +90 roll achieved89.612deg with jaw-position residual refusal; continuous+45 achieved44.929deg/reached=true. Return release left tube inverted. Final side approach hit joint5 firm-rise2.27Nm/backoff0.053rad, displaced tube; no grasp. Empty100mm retreat worked. Arm3 being parked.

## Verdict

Failure evidence, not a certified reset method. Final cap-up support and post-park persistence are unresolved. Wrist camera/cable can contact rack or tube; aperture alone cannot establish empty/held state.

## Earlier results and verdicts

- 2026-12-11 (labowner, results): No independently upright tube. Rack-top pickup/lift/righting retained8.5mm; recovery grasps9.7mm and8.4mm. Two releases missed insertion, leaving the same tube on the tabletop. Rack shifted during low carry. Later opposite-roll regrasp closures0–0.8mm despite paired measurements. Native final descents frequently8–27mm short. Front/side accepted; no calibration initiated.
- 2026-12-11 (labowner, verdict): Failed reset; do not promote as successful manipulation. Distinguish wrist-camera assembly from fingers, and verify actual insertion after release. Opposite-roll regrasp remains unproven.
- 2026-12-11 (labowner, results): Initial releases missed; a rim-snag recovery briefly left a tube upright, but it toppled during parking. A new rack-top grasp held at 8.9 mm and lifted 140 mm. Further placement recovery in progress.
- 2026-12-11 (labowner, verdict): Not a successful final reset yet. Actual post-park standing is required; camera cable may topple a released tube.

Tried by labowner on 2026-12-11; last updated by labowner 2026-12-11.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/carry/right-bottle-from-reviewed-cap/green_reset3`; left behind: rack_retry/measure/selected.png, recovery1/aim01/phase/eye/look0/eye.jpg, recovery1/aim01/phase/eye/look1/eye.jpg, recovery1/aim01/phase/eye/look2/eye.jpg, recovery1/measure01/selected.png, recovery1/predict01/front.png, recovery1/predict01/side.png, recovery2/measure/selected.png, recovery2/predict01/front.png, recovery2/predict01/side.png, recovery3/aim01/phase/eye/look0/eye.jpg, recovery3/aim01/phase/eye/look1/eye.jpg, recovery3/aim01/phase/eye/look2/eye.jpg, recovery3/measure/selected.png, recovery4/measure/selected.png, recovery5/measure/selected.png).

## Update notes (from the weekly refresh)

- 2026-12-11 (labowner): what (as this caller put it): Adapt green_reset2 with fresh rack measurements and reviewed endpoint placement. Includes reusable inspectAndReportFallen(tools, view, report) entry in carry/right-bottle-from-reviewed-cap/green_reset3/inspect_fallen.js, composing public look and report_fallen; reviewedPhase composes each native motion and camera evidence.
- 2026-12-11 (labowner): what (as this caller put it): Adapt green_reset2 to reset lying arm3 microtubes using fresh rack grids, actual tip/rim correspondence, public Cartesian phases and native wrist-roll APIs.
