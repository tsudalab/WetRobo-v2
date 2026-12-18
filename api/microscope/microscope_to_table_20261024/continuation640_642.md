# Continuation640–642, 2026-10-25

Goal remains active: each microscope removal and return within10seconds.
Latest repeated find_api→TopGrasp request was already fulfilled in51c94287,
with actual630body grasp,631lift and633carry evidence. Promotion request
20261025-labowner-b5263a covers that grasp composition, not a full transfer.

Fresh640all-camera images showed small flask independently lying on its broad
side beside microscope base; gripper empty/open. Head and side calibration
checks currently pass (0.48degrees and4.53degrees respectively); RealSense
robot calibration remains refused. No transform was changed.

Timing inspection identified repeated native setup/settle costs. Existing
native Cartesian path shares them across knots. Existing axis-only solver
fixes q6 and therefore does not preserve full body orientation. Search found
no full-orientation path composition; plan_jaw_carry only filters candidates.
Extended the existing shared pointing solver and Arm.plan_path/move_path with
an optional measured full-rotation objective. Existing move_reviewed adapter
forwards it; no controller duplication or additional movement threshold.

641preview and642actual empty upward motion used50mm along normalized runtime
vertical as a run hypothesis. Actual642 native duration6.4764428seconds,
adapter including images9.1235093seconds. Endpoint residual1.5480353mm and
full-rotation residual0.8253314degrees from measured joints. Actual all-camera
review showed open empty fingers higher, similar orientation, small flask and
other objects unchanged. Event-only resume recorded kindnull. This is an empty
motion test only; no new grasp, stable loaded placement or10second leg claim.

Current measured state after642 (historical evidence, remeasure before using):
ee[.1744,-.0682,.9093]m, q[-.90947,1.2706,-.44797,-1.56703,-.61331,-1.572],
gripper.9914. Small flask remains on table, stage empty; own labowner lease.
No motion process is pending. Do not resume642with movement arguments.

Next physical trial must relocalize the body, use the current face-alignment
grasp API, and verify a real body lift. Use the rotation objective for loaded
carry only after reviewing the current route. Endpoint rotation preservation
does not prove the orientation between knots, nor independent support.

## Continuation643–647

643 used existing capture_and_measure in reviewed_vertical_move. Current head
selected actual two pad interiors and body centre;20mm body height is explicitly
a transparent-object hypothesis, not a depth measurement. Table fit RMS1.69mm.
644preview/645actual used a fresh head relative measurement to hover100mm above
that body centre. Both imported the existing full-rotation path adapter.645
native6.996139s, complete capture/measure/move/capture11.112265s; endpoint
1.342491mm and fullrotation1.292081deg. All-camera review confirmed empty open
hand translated above unchanged body. Event-only resume recorded kindnull.

646 invoked find_api inside TopGrasp and required body-face review. Head showed
diagonal finger-to-finger direction relative to short body end. Existing public
jaw-preserving pointing correction selected65degrees absolute inclination from
runtime down, among explicit45/55/65hypotheses. It moved through existing
move_reviewed, reached position residual1.35mm and axis error0.3degrees. Setup
and segmented motion took about50seconds, not an efficient transfer. Afterward
head fingers overlapped; the far endpoint was honestly markednull.647 kept the
pose unchanged and reviewed side instead. Both endpoints were visible but
remained oblique to the short body face. Both attempts end
needs_body_face_alignment. No descent or closure was dispatched in646/647.
Do not treat numerical pointing success as visual body-face success. Both
fingers and body are still separated; no collision or object shift observed.

Latest647 stationary pose: ee[.2136,-.1201,.9367],
q[-.82247,1.53863,-.54864,-.57275,-.52454,-1.58746], gripper.9914.
Remeasure rather than replay. Small flask independently lies on table beside
microscope base; stage empty. Own lease renewed during646. All child motion
processes have exited. New body direction is not yet accepted as aligned.

The pending vertical-move→raw-detail chain was searched, no composition found.
Added optional detail_camera/box/scale to existing reviewed_vertical_move,
importing TopGrasp.render_review_detail, which imports existing face/pixel_zoom
APIs. --resume-detail only appends actual-image evidence without capture/motion.
Exercised on645receipt; published original-pixel head crop:
http://100.64.0.1:8090/analysis/labowner/face-detail-1792867276193660699.png
Missing post-motion images never fall back to pre-motion current evidence.
Publication failure retains local detail; retry now retries a failed publication.
84relevant vertical/capture/detail tests and5grasp-detail tests pass. This code
is currently uncommitted alongside earlier authorized vertical/measurement
work; no promotion for the new full-orientation/detail extension. Commit551ec38a
contains native fullrotation patch and empty642evidence only.
