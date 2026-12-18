---
name: purple2-rack-first-transfer
description: Reviewed rack relocation followed by indexed same-rack microtube transfer, composed from the existing rack, tip, grasp and route APIs.
---

Use `run.py --config CONFIG --phase PHASE --output NEW_DIRECTORY` through
`../reviewed_phase.js`, which captures after motion and supports `lookBefore`.
This extends the parent unit's `microtube_grid_transfer.py`; it calls lower APIs,
does not copy their motion logic, and changes no calibration or native guards.
All positions are current measurements in the supplied configuration.

## Fast start in a new place

1. Read runtime facts and camera readiness; acquire only the task's allowed arm.
2. `grid`, inspect its actual overlays, and `plan_rack` using a reviewed empty
   end and task-supplied contact offset, engagement, lean and slide distance.
3. `rack_approach`, `rack_lower`, then `rack_push` with image review after each
   slide. This is intentional supported rack sliding authorized by the operator;
   it is an exception to ordinary lift-before-sideways guidance.
4. `rack_finish` withdraws and measures. Use `review_measure` when the grid misses
   end rows/columns: it calls the earlier run's reviewed corner-addressing API.
   Validate corners and the physical rim; do not accept semantic lid picks.
5. `select` names the source and destination. `inspect_destination` verifies
   vacancy, `prepare_source` calls the actual-fingertip measurement, and `grip`
   pauses for open-hover and across-pad reviews. Enter `continue` only after review.
6. A miss is recorded immediately. `plane_aim` optionally measures a lateral
   correction using a reviewed fingertip at the rim's height; this conditional
   single-view result is a hypothesis. Reopen before correcting. No automatic retry.
7. `lift`, verify actual attachment and upright direction; refresh the grid.
   `select_carry` maps a reviewed incomplete-grid origin into full-rack indices.
   `carry`, `lower_tip`, `seat`, inspect insertion, `release`, then verify standing.
8. `finish` reverses the recorded route, parks, and measures the final grid.
   Review images, release the lease, record each unit and report the outcome.

## Observed trial, 2026-12-11

Three35mm pushes from the empty far end moved the source region nearer arm1.
The first grasp missed at1.1–1.2mm. A phone5 lateral correction
[-4.99,-2.435,+2.435]mm and12mm commanded engagement led to11.9mm closure,
12.0mm through a43mm extraction and carry. Those values are this run's evidence,
not future targets. Row4,column0 went to previously empty row1,column0.
The rack shifted/rotated during closing, and its pre-existing lying tube was
displaced to hang/lean over the near edge (fallen1211-0131-1).
The final native grid recovered5x16 and matched the inserted destination.
Arm1 visibly folded; park reported reached=false with0.0539rad residual.

## What depends on this bench

Accepted phone5/head transforms, rack deck/colour facts, wrist mounting and arm
geometry. Head semantic picks repeatedly confused fingertips and tube/lid; phone5
resolved the actual parts. Small stereo ray gaps did not establish identity.
Final independent standing and grid overlay, not commanded coordinates, establish
placement. This was a roughly25-minute supervised attempt, not an autonomous or
timed replay. The helper imports the existing parent transfer and earlier reviewed
measurement runner; retain those dependencies when sharing.
