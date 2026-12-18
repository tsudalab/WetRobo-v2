# reviewed_image_supported_flask_push

**Status: tried**

Existing probe_image_goal now imports existing empirical local-response fit and reviewed_vertical_move, producing one proposal/native move/all-camera receipt. Manually reviewed RGB landmarks and measured arm feedback; no head depth or registered transform.

## Setup

Current foreground clear pink-cap flask on firstbench. Head RGB only; accepted side/RealSense metric views. Microscope reconstruction round03 partial, oversized stage mask, stage height0.185943m measured; motion_ready=false and collision_ready=false retained.

## Measured results

Prior2026-10-28: body118/119 pushes and cap pickup126/127/129 worked; microscope release154/156 failed and later closes178/182 were empty. New2026-10-29 placement01: shoulder close empty ratio0.0014286; several supported pushes only rotated/slightly shifted foreground clear flask. The flask neck overlaps a camera cable and the foreground support obstructs approach. Neck_hover produced head-background shift with native joint1 rise0.607Nm/joint4 rise0.522Nm while side/RealSense backgrounds stayed stable; suspected camera/support/cable contact marked collision, not identified by geometry. Calibrated side/RealSense do not see this foreground pickup contact. Final6506.9 head image shows flask on tabletop and empty microscope stage. Empty retreat native residual2.768mm succeeded; public park folded arm but reached=false worst0.0534rad; lease released. No retained grasp, lift, placement or imaging in this attempt.

## Verdict

This layout did not yield reliable grasp or sufficient inward relocation. Reposition camera support/cable or obtain a metric contact view before repeating; start from fresh object/camera state. Do not reuse old head-image response after camera movement. Empty withdrawal/evidence/renewal composition is verified and promoted20261029-labowner-8d2e14; this is not placement certification.

## Earlier results and verdicts

- 2026-10-28 (labowner, results): body118 push after15mm lowering moved cap about head100,270 to140,330 and rotated supported flask. body119 pushed into side/RS fields. Fresh side opaque pads heights106.46/110.03mm and cap20.45mm led to native relative approach body123. body126 close stopped37.1mm ratio0.5314; body127 and129 lift imagery verified flask followed; carrying ongoing. First broad fit missed by45,-40px, local fit was updated, no metric-accuracy certification.
- 2026-10-28 (labowner, verdict): Supported push and subsequent cap pickup worked; completed microscope placement remains unproven. Promoted combined image/move API43a1e6bb, not a general calibrated head camera.
- 2026-10-29 (labowner, results): body118/119 supported pushes worked; body126 cap close37.1mm and body127/129 images verified lift. Carry to microscope succeeded but body154 end-face support review was false: release tilted flask and body156 withdrawal dropped it to table. Microscope displaced in body143/145. Recovery push169 moved cap about60px inward but later body/shoulder closes178/182 were empty0.7/0.8mm. Final185 fresh head image: new flask on foreground table, stage empty, arm empty and withdrawn. Public park reached=fal
- 2026-10-29 (labowner, verdict): Only local push and cap lift were demonstrated; no supported placement or reliable body grasp. Do not treat projected end-face overlap or contact torque as support verification. Latest close/capture composition exposes current observation/trial reason, tests81 passed, real success pending; not promoted.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-29.

## Update notes (from the weekly refresh)

- 2026-10-28 (labowner): what (as this caller put it): Existing local RGB image-motion composition pushed a tabletop flask into view, followed by cap grasp/carry trials and an unsuccessful microscope placement.
- 2026-10-29 (labowner): what (as this caller put it): Existing reviewed image-guided supported-push approach, now also exercised through reconstruction/scene-receipt -> native reviewed motion -> multicamera evidence. Positions are measured anew; head depth and remembered camera transforms are not used.
- 2026-10-29 (review, from a session): (reviewed_image_supported_flask_push) tried: The flask rotated and shifted slightly but did not enter usable pickup views. A subsequent closure reached the empty baseline of 0.0014286 aperture ratio; no grasp, lift or placement was verified. This rerun did not establish a recovery route to a visually verifiable grasp. Use instead: Establish a visible metric contact region or clear the obstructing camera support/cable before another grasp attempt, while retaining the lift-first policy for transfer..
