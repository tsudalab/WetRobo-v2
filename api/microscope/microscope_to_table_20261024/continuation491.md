# Retained flask after lift490 and composed search/capture491

The microscope/table goal remains active and unachieved: each complete direction
must take at most10s. This continuation made physical progress by recovering a
real cap grasp and lifting the whole flask clear of the table. Do not park/home
or open the hand while it holds this flask. No stop was issued and no process
or motion is pending. Check current ownership/state and fresh images next.

## Current verified condition

Large clear flat flask with pink cap is held by arm1, aperture0.5143 in the
stationary search_capture491 all-camera result. Head and side show the entire
body clear of the table; RealSense shows the same body hanging from the cap.
The body is tilted, not certified level. The small flask remains on the table.
Use current measurements for the next route, not any endpoint recorded here.
Head/side calibration registered and independent table checks passed; RealSense
robot transform remains refused, so its imagery was used only visually.

## Successful grasp evidence and limitations

- cap480_side sampled the opaque cap and closed tip with existing measure_scene.
  Selected cap surface was13.323mm above the measured plane; tip67.623mm.
  Robot-relative difference was[0.100418,-0.039494,-0.042003]m. Nearby cap
  samples varied in depth; this was a relative approach hypothesis, not precise
  fingertip metrology. The final5mm tip-height choice was explicitly a hypothesis.
- open482 reopened the known empty hand. approach483 did not move because its
  elevated horizontal waypoint had8.51deg native axis residual. The same final
  target used as one diagonal approach484 executed, residual2.307mm, full11.401s.
- Head rear finger was occluded. A first apparent centre-offset interpretation
  was corrected after examining actual detail485 crops; no invented far fingertip
  was used. Side showed opposing-side projections. close486 was one explicitly
  uncertain closure trial, stopping37mm open/ratio0.53, not automatic grasp proof.
- lift487 was not dispatched (2.24deg native axis error). lift488 increased the
  inward component and actually moved the same body upward with the hand;
  aperture0.5171, residual2.758mm, full10.546s/lower8.203s. Far body end was still
  near the table, so whole-body clearance was not yet claimed.
- lift489 was not dispatched (4.09deg native axis error). lift490 used a larger
  inward component with60mm rise; actual all-camera images show the entire body
  clear of the table. Aperture0.5143, residual2.345mm, full10.573s/lower8.181s.
  These were grasp-verification/clearance moves, not completed microscope transfers.

## Repeated chains

All new approaches/lifts used reviewed_vertical_move's imported current-relative
waypoint API. approach483 consumed actual withdraw478 event review; lift487
consumed approach484 review; lift489 consumed lift488 review, without replaying
any prior motion. lift490 still awaits its own event review before a next move.
Its actual views are lift490/move/move/views/report.json; no observed collision,
slip or target loss. Do not infer event approval for a future movement.

Latest user reminder was find_api -> capture_views. That API already exists:
capture_views.py --search-first --find-api-query QUERY. Used it immediately as
search_capture491; both stages succeeded in2.950s with current state/images in
capture_search.json. Existing optional regions and selections modes are supported
(selections uses all runtime cameras). Twenty no-arm tests passed. Documentation
now makes the search-first invocation explicit; no duplicate implementation or
promotion was created. Existing pending promotion7f6847 includes this lower API.

Next work: measure the microscope receiving surface from current views, plan
the full carried body route and supported placement using existing APIs, then
time whole removal/replacement cycles. Do not conflate8s movement or2.95s capture
with the user's ten-second-per-direction transfer goal.
