---
name: image-directed-payload-tilt
description: Rotate an attached flask toward an operator-identified fixture using freshly reviewed cap and bottom anchors, public pose checks and actual-image verification.
---

Use `experiments/camera_near_flask/image_bottom_direction.py` to create the
image-direction hypothesis and anchor overlay. Inputs are current observation,
supported attachment observation, reviewed cap, bottom and fixture image points.
Read runtime arm/camera facts first. This tool never alters calibration or moves.

Example (coordinates are run inputs, not portable defaults):

```sh
python experiments/camera_near_flask/image_bottom_direction.py --hub-root HUB \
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

## What depends on this bench

Current adapter expects CW90 display, this workspace's public five-joint pose
predictor, and its accepted camera transform. Pixels, masks, fixture position,
source attachment and object extent must all be reviewed anew elsewhere.

## Fast start in a new place

Check runtime facts and accepted camera; verify held payload; select current
cap/bottom/fixture anchors; generate hypotheses; run full guards; inspect actual
direction. Setup time and cross-bench replay have not been measured.
