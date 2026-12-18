---
name: image-directed-payload-tilt
description: Rotate an attached flask toward an operator-identified fixture using freshly reviewed cap and bottom anchors, public pose checks and actual-image verification.
---

Use `microscope/camera_near_flask/image_bottom_direction.py` to create the
image-direction hypothesis and anchor overlay. Inputs are current observation,
supported attachment observation, reviewed cap, bottom and fixture image points.
Read runtime arm/camera facts first. This tool never alters calibration or moves.

Example (coordinates are run inputs, not portable defaults):

```sh
python microscope/camera_near_flask/image_bottom_direction.py --hub-root HUB \
  --observation CURRENT --source ATTACHMENT --cap CX CY --bottom BX BY \
  --destination DX DY --output DIRECTION
```

Generate candidates with `plan_jaw_carry.py --image-bottom-reference
DIRECTION/reference.json`. Preserve the operator's cap constraint. Rank actual
predicted cap-to-bottom image direction; do not substitute tool-axis change,
an assumed source cap direction, or the phrase 'body inward' for visual success.
Use `rank_carry_payload.py` for preliminary whole-payload and workspace checks.
Every executed candidate still requires the full `payload_move.py` native,
articulated and payload checks with fresh reviewed masks, own lease and guards.
Review each actual after-image and identify cap/bottom again before continuing.

Equal camera depth of the two anchors is explicitly a hypothesis. Transparent
glass depth and an FK angle are not independent object-orientation measurements.
Occluded cap anchors are approximate. Refresh them rather than carrying their
derived 3D axis forward as fact. No release or support certification is provided.

On 2026-10-18, operator clarification was 'bottom toward microscope'. Run08
turn3 and turn4 executed under all guards, but the operator explicitly rejected
the claimed success: the bottom was still in front. Screen-right displacement
does not establish depth toward the microscope. Treat this as failed visual
verification, not a demonstrated directional adjustment. Earlier run07 visual
claims were likewise rejected. Depth-aware hypotheses remain experimental.

Later `run08/depth_turn1` physically executed a signed camera-depth candidate.
The actual red cap face became visible toward the side camera, while the body
was occluded. Aperture increased0.020 and passive q6 shifted0.031rad; attachment
must be revalidated before carrying farther. No supported placement was achieved.
The optional depth-offset bounds are declared hypotheses, not measurements.

The operator subsequently reviewed `depth_turn1` and said the direction looked
good. Preserve that measured full orientation as the new directional reference;
do not revert to either rejected screen-only criterion. This confirms the chosen
direction, not support contact or permission to release unsupported payload.

The subsequent `run09/inward1` 70 mm inward carry lost the grasp despite native,
articulated and payload preflight passes: aperture fell from0.5271 to0.0014.
The flask appeared upright, cap-up near the stage edge, but independent support
was not verified. No deliberate release occurred. A proposed empty upward
retreat was not dispatched because image correspondence failed after the scene
became dark. Retention and supported placement are not proven by this trial.
The frozen attached envelope becomes invalid immediately upon grasp loss.

## Current two-view direction adjustment

`cap/cap_rotation/review_body_vertical.py` now exposes
`review_lines(hub_root, views, lines, output)` with keyword arguments. It reuses
the exact saved multiview frames and accepted camera rotations to intersect
image-line direction planes. The CLI accepts `--second-lines` for a second
in-plane edge direction and returns a face-normal hypothesis. No transparent
depth is used. The two directions need not come from identical endpoints, but
must represent the same physical direction across cameras. Cap-to-bottom and
face-edge directions are different when the neck is inclined. Record that choice.

The existing `fit_move_capture.py` can forward `source_normal` and
`target_normal` to `paired_reach` and `level_destination`, then execute the
public Cartesian move and capture all views. The requested normal may also
represent a body-axis direction. A horizontal body axis does not prove a level
broad face. Inspect the entire object and supported contact separately.

On 2026-10-24, held-flask trial `tilt409` changed the manually measured body-axis
angle from 51.09 to 69.27 degrees from runtime up, toward horizontal. The optimizer
requested 90 degrees; that target was not reached visually. Public flange residual
was 10.33 mm and tool-axis error 5.7 degrees. Aperture remained 0.5257 and the flask
remained held. Eleven native segments took 80.62 seconds in the public motion
call; full composition 89.20 seconds. This is a demonstrated directional
adjustment with underreach, not placement or a ten-second transfer.

Use the new direction target only with fresh reviewed source geometry. Do not
reuse the trial's pixels, normals, poses or approach offsets at another state.
The two-direction face estimates in `face402` and `face403` differed by roughly
4 degrees and their edge angles were not orthogonal; these are coarse visual
hypotheses, not calibrated shape metrology. Robot-free tests exercise geometry
and forwarding; they do not certify attached-object rigidity.

## What depends on this bench

For actual fixture support confirmed by the operator, the existing
`microscope/microscope_stack/release_reviewed_support.py` accepts
`--operator-support 'actual current quote'` instead of `--metric-support`.
This records a person observation, not a fabricated contact-timing or metric
result. Retain the current image-bound review and inspect opening clearance.
`--capture-all` returns all current views after the existing public opening.
Never infer such a quote from silence or from a previous placement.

On 2026-10-24 the operator answered `乗ってる` to the current stage-support
question. `release417` opened from 0.5257 to 0.9914 in a 1.004 s ramp; opening,
settling and capture together took 5.252 s. All three images showed the flask
remaining on the stage. The separate empty `retreat418` then left it there,
verifying independent support. No ten-second complete transfer was established.

Current adapter expects CW90 display, this workspace's public five-joint pose
predictor, and its accepted camera transform. Pixels, masks, fixture position,
source attachment and object extent must all be reviewed anew elsewhere.

## Fast start in a new place

Check runtime facts and accepted camera; verify held payload; select current
cap/bottom/fixture anchors; generate hypotheses; run full guards; inspect actual
direction. Setup time and cross-bench replay have not been measured.
