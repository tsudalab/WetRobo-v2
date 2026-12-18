# camera_near_flask_visual_tilt

**Status: in_use** — use instead: Revalidate attachment/whole body using last image plus measured motion and current cap evidence; resolve uncertainty from aperture/passive-wrist changes before further transfer. Do not release on model-only footprint.

Guarded carried-flask pointing and jaw compensation with current silhouette reviews; attempt to follow user requested opposite tilt.

## Measured results

User reviewed run08 depth_turn1 and said direction looked good. Red cap face towards camera; final settled q[-.61849,2.01641,-1.38708,-.67061,-1.13586,-1.93259], aperture.5271 stable at run09 baseline. Direction accepted; no supported placement yet. Added preserve-rotation-deg candidate filter to prevent inadvertent roll during following Cartesian carries.

## Verdict

Accepted local tilt direction, not zero-start replay or placement certification. Earlier screen-only criteria remain rejected.

## Earlier results and verdicts

- 2026-10-18 (labowner, results): Run07 reverse5 and continue6 executed with native/tool/payload guards; final q=[-0.48672,1.72749,-1.51514,1.73437,0.04229,-1.96337], aperture0.5071. User explicitly rejected assistant claim that body protruded opposite microscope. Additional move had completed when stop_arm returned; fresh state moving=false. Bottom still visible. Placement not achieved.
- 2026-10-18 (labowner, verdict): Visual direction criterion failed; do not certify tilt success from FK surrogate or numerical change. Currently holding pending direction clarification.
- 2026-10-18 (labowner, results): Operator clarified bottom toward microscope. Run08 turn1 and turn2 refused before dispatch (payload collision prediction; intermediate flange outside workspace). Turn3 and turn4 executed. Turn4 residual1.66mm, axis0.3deg, payload clearance51.66mm vs21.44mm. Actual image shows bottom toward microscope relative to held neck; flask still clamped. Current q[-.43593,1.72505,-1.46749,.54802,-.15694,-1.96337], aperture.5071. Flat support and placement remain unverified.
- 2026-10-18 (labowner, verdict): Local visual directional adjustment observed; no placement or replay certification. Earlier run07 rejected visual claims are not success evidence.
- 2026-10-18 (labowner, results): Operator rejected run08 turn4 success claim: bottom still in front, despite apparent screen-right motion. Current q[-.43593,1.72505,-1.46749,.54802,-.15694,-1.96337], aperture.5071, arm held. No placement motion dispatched after turn4. Both run07 and run08 success claims are retracted. Depth-aware signed camera-distance hypotheses now being planned, not executed.
- 2026-10-18 (labowner, verdict): Image-only equal-depth criterion is insufficient; do not promote as verified success. Operator says bottom must move toward microscope in depth, away from camera.
- 2026-10-18 (labowner, results): Run08 depth_turn1 executed under all public guards: residual3.46mm, axiserror1.6deg, payloadgap21.895mm vs21.890mm. Actual after-image shows red cap face toward side camera; body/bottom occluded by gripper. Aperture changed.5071 to.5271; passive q6 changed -1.96337 to-1.93259. Whole-object attachment/orientation and stage support not certified. Overhead has no fresh stream; head disconnected. Current held q[-.61849,2.01641,-1.38708,-.67061,-1.13586,-1.93259].
- 2026-10-18 (labowner, verdict): Depth-directed motion executed, cap-face observation recorded; no placement or whole-body visual success claim. Earlier run07/run08 screen-direction success claims remain retracted.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/camera_near_flask/visual_tilt_method`).

## Update notes (from the weekly refresh)

- 2026-10-18 (labowner): what (as this caller put it): Image-directed payload tilt; entry microscope/camera_near_flask/image_bottom_direction.py. Current cap/bottom/fixture anchors generate explicit equal-depth hypotheses; plan_jaw_carry image-bottom ranking then full public carry checks.
- 2026-10-18 (labowner): what (as this caller put it): Experimental image-anchor payload orientation planning; screen-direction criterion failed to establish requested depth.
- 2026-10-18 (labowner): what (as this caller put it): Experimental cap/bottom-anchor carried-flask rotation; screen-right surrogate failed, followed by signed camera-depth hypotheses.
- 2026-10-18 (labowner): what (as this caller put it): Operator-reviewed depth-directed flask tilt. Entry image_bottom_direction.py depth hypotheses plus guarded payload_move.py; preserve full accepted orientation in subsequent transport.
- 2026-10-18 (review, from a session): (camera_near_flask_visual_tilt) tried: The operator rejected the chosen rotation direction and the agent's claim that the body had changed sides. A further motion had already completed when the stop was sent; the desired tilt remained unverified. The final clarification directed the bottom toward the microscope. Choose and verify rotation from identified cap, bottom and stage landmarks; these trials did not establish the intended final orientation. Use instead: Evaluate a bounded candidate by whether the bottom moves toward the microscope and more body lies over its support area..
- 2026-10-19 (review, from a session): (camera_near_flask_visual_tilt) tried: The initial image-left/right interpretation was rejected by the operator because the bottom remained camera-side. A subsequent rotation exposed the red cap face toward the camera and received the operator's approval, although the body and bottom were occluded. Use depth-sensitive orientation evidence and operator review; image-left/right displacement alone did not establish the required rotation.
