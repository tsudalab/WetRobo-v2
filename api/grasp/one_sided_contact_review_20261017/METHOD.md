# one_sided_contact_review_20261017

**Status: interrupted**

Operator-corrected per-finger contact review following side-camera visual direction alignment and guarded body descent.

## Setup

arm1 own lease, side camera only, accepted camera unchanged, public guarded Cartesian/contact/grip adapters; no actuator-guard changes.

## Measured results

Empty close0.0043 vs baseline0.0014 shifted source on table; empty hand lifted approximately50mm then reopened0.9786. Fresh recovery calibration heldout0.786px, physical independent image-goal3.258px failed2px criterion; model prediction2.525px. No approach/descent/closure after failed validation. No successful body grasp or stack. Side camera only; guards/calibration unchanged.

## Verdict

Operator correction saved as knowledge167 and both reusable skill handoffs updated/validated/shared. Current clear open-hand checkpoint recovery_map/image_goal01/pose. Must resolve local image correction and opposing finger geometry before another descent/close; do not infer readiness from approved line orientation or global load.

## Earlier results and verdicts

- 2026-10-17 (labowner, results): One-sided image-right fingertip contact was followed by an erroneous in-place close. Opening settled0.0043 vs empty0.0014; source remained tabletop and shifted. Empty hand retreated approximately50mm and reopened. Original local image probe1.125px passed; later frozen-map residual3.59px requires local refresh. No body grasp/lift/stack success.
- 2026-10-17 (labowner, verdict): Treat alignment and load as separate from grasp readiness. Check both distal tips against opposing sidewalls and keep depth overlap unknown when occluded. Exact operator correction recorded and both reusable skills updated, validated, installed, imported.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack/run07_aligned_grasp`; left behind: calibration_base/frame.npz, calibration_base/raw.png, calibration_base/upright.png, center_body/move/after.png, center_body/move/before.png, center_body/move/sweep/articulated-sweep-1792220119465519385.npz, center_body/observation/frame.npz, center_body/observation/raw.png, center_body/observation/upright.png, center_descent1/observation/frame.npz, center_descent1/observation/raw.png, center_descent1/observation/upright.png, center_descent2/center_descent2-b7570e8675be-all-path-blockers.jpg, center_descent2/observation/frame.npz, center_descent2/observation/raw.png, center_descent2/observation/upright.png, center_descent2_reviewed/observation/frame.npz, center_descent2_reviewed/observation/raw.png, center_descent2_reviewed/observation/upright.png, center_track/baseline-mask.png).

## Update notes (from the weekly refresh)

- 2026-10-17 (labowner): what (as this caller put it): Per-finger contact review after operator identified image-right-only contact during an aligned body grasp; empty-hand recovery and independent local correction validation.
