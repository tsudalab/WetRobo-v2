# Continuation 613–616, 2026-10-25

The microscope/table ten-second-per-leg goal remains active and unachieved.
Current arm is holding the small flask by its body above the table. Do not
reset/home or open as if empty. Preserve current orientation and own lease.

## API request118

Searched find_api with calls grasp_from_above/audit_calibration_depth; no existing
composition returned. Extended existing TopGrasp._save to attach review_detail
from current review_views, preferring postclose_views after closure. It imports
existing face_alignment.render_alignment_detail -> audit_calibration_depth.pixel_zoom.
Existing face camera/box/scale inputs select the post-action crop; no box means
full original frame. Return source SHA256, capture time, crop, scale, render time
and URL. Content-addressed artifacts avoid repeated rendering and invalidate when
source pixels change. Errors retain physical status and local evidence; no new
motion gate. HubAlignmentAdapter.publish_detail is now static (uses no Arm).
CLI returns snapshot and review_detail alongside the previous result fields.

Four new arm-free tests plus69 existing TopGrasp tests and13 face-alignment tests
passed:86 total. No success inferred from tests. Directive118 acknowledged.
Actual integrated use: body613 observe rendered fresh head crop in0.0304s;
body615 approach and close generated current RealSense crops in0.0112s/0.0102s.
Method grasp-from-above updated as tried. No promotion requested yet; full
microscope transfer is not successful, dependencies include other pending work.

## Physical continuation and observations

- body613 approached down55mm, measured51.97mm; no load fault, but far pad shallow.
  A fresh observe via modified TopGrasp preserved the same stationary pose.
- body614 attempted review in head, where hand obscured reference face and both
  matching pad landmarks. Marked unknown/negative rather than copying old pixels.
  No movement. Do not treat needs_body_face_alignment as a need to rotate:
  it was a visibility issue, resolved by changing the review camera.
- body615 reviewed face in RealSense RGB/camera-frame geometry, without using
  its refused robot transform. Kept approximate body-aligned axis; no extra roll.
  Requested20mm down, achieved roughly17mm. Native endpoint residual3.14mm,
  axis request error0.6deg; no load fault. Actual images placed both pads beside
  opposing body walls. Reviewed all three cameras; closed with0.4s ramp/0.8s settle.
  Measured aperture0.41143, width28.7mm, settled=true, no load fault. Body centered
  slightly during closure, no visible tip-over/slip. Integrated event review kind
  null; no invented error event. Closed_unverified status was correctly retained.
- body616 lifted40mm via existing reviewed_vertical_move with1.5s duration input,
  payload phase for an initial attachment verification (not transport).
  Measured flange delta[1.3,24.1,24.1]mm, true upward34.08mm. Residual6.04mm is
  preserved as native goal_unconfirmed; not a reason for a tiny corrective move.
  All three actual images show the same body and cap following the hand and
  clearing the table. This verifies the body grasp. API total10.8713s, movement
  stage8.2053s, capture-before2.2354s; native motion pass1.5s.

Latest historical measured state (remeasure, never replay):
q=[-0.23787,2.19,-1.73922,0.37085,1.07116,-2.07602],
ee=[0.4504,-0.0479,0.8529]m, aperture0.41. Flask is attached, microscope stage empty.
Head/side calibration registered and checks passed; RealSense transform refused.
Own lease labowner remained active. No motion process pending at this note.

Current verified lift image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792863435435473581.png
Postclose integrated detail:
http://100.64.0.1:8090/analysis/labowner/face-detail-1792863379593623339.png

Next: measure/review current microscope stage and attached-body envelope, then
carry/place through existing composed APIs. Keep body-first, preserve accepted
orientation, descend to reviewed support with native load evidence and actual
images; do not infer support from an unclassified torque increase. Never replay
old pixels/poses, repeat separate capture/measure or grasp/crop commands, or call
report_success for the whole transfer based only on this grasp.
