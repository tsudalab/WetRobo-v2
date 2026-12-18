---
name: inspect-grasp-alignment
description: Overlay a projected rectangular object face and a finger-to-finger line on an unchanged camera image, then compare their image-space directions. Use for visually reviewing gripper orientation, including a flask bottom opposite its cap; this produces annotations and measurements, not robot motion.
---

# Inspect grasp alignment

Use the portable Python API/CLI in [scripts/grasp_alignment.py](scripts/grasp_alignment.py).
It requires Python 3 and Pillow, with no hub or robot connection.
Install its dependency with `python -m pip install -r requirements.txt`.

## Choose the face and corresponding finger landmarks

Work on one saved, correctly oriented original camera image. All points must
refer to that exact displayed image. Do not mix raw-camera coordinates with a
rotated display, different captures, or generated explanatory images.

For a flask, labowner's "bottom" means the short end face opposite the cap, not
the broad culture surface. Review that identity from the current scene.
Select its four visible projected corners A, B, C, D in boundary order:
A/B on one width edge, D/C on the opposing width edge. A rectangle in space
usually appears as a quadrilateral in the camera. Do not force its projection
to an axis-aligned screen rectangle. Missing/occluded corners are hypotheses;
state that in provenance, and obtain a clearer view if the decision needs them.

Select P and Q on matching physical landmarks of the two actual fingers.
For example, use the midpoint of each distal fingertip edge. Use the same part
and height on both fingers; do not mix a fingertip with the housing or a shadow.
Record exactly which landmarks were used. If a fingertip is hidden, don't
substitute a model projection and call it an observed point.

## Analyze and draw

Create a selection JSON tied to the original file's SHA-256 and dimensions:

```json
{
  "schema_version": 1,
  "image_sha256": "SHA256_OF_THE_EXACT_IMAGE_FILE",
  "image_size_px": [960, 720],
  "coordinate_space": "normalized",
  "face_corners": [[0.20,0.60],[0.40,0.62],[0.39,0.75],[0.21,0.73]],
  "finger_points": [[0.20,0.40],[0.40,0.42]],
  "finger_landmark": "Midpoint of each visible distal fingertip edge",
  "provenance": "Synthetic schema example only; replace with reviewed current-image selections"
}
```

The example coordinates are a schema illustration, never motion inputs.
Pixel coordinates are also supported with `coordinate_space: "pixels"`.
For a circular cap or another face without four visible corners, replace
`face_corners` with `reference_line: [[x0,y0],[x1,y1]]`, and add `target_id` and
`face_landmark` describing the physical target and chosen in-plane reference.
Do not supply both reference forms. This records a projected direction, not a
full 3D plane. Never invent corners on a cap merely to fit the rectangle schema.
Normalized x/y span pixel centres 0 through width−1/height−1.
For resized or new images, inspect again and create a new hash-bound selection.

```bash
python scripts/grasp_alignment.py --image IMAGE --selection SELECTION.json --output NEW_DIRECTORY
```

Python callers can import `analyze_alignment(image_bytes, selection)` for the
geometry or `write_overlay(image_path, selection, output_dir)` for artifacts.
The output directory must be new. Results include:

- Red A–B–C–D outline of the selected end face.
- Cyan reference line joining the midpoints of AD and BC.
- Yellow P–Q finger line, using the selected physical landmarks.
- Acute angle difference in [0°,90°], unchanged if either line is reversed.
- Full-frame/detail SVGs, original image bytes, selection and JSON report.

Detail bounds derive from all six points rather than fixed bench pixels. SVGs
embed the original image bytes; optional PNG previews can be rendered from the
SVG using a standard SVG renderer. Preserve the SVG/JSON as the exact record.

## Interpret and continue

For the cap FRONT plane identified by labowner on 2026-10-24, the 2D API below is
only a projection diagnostic. The grasp flow internally calls
`scripts/face_plane.py::measure_face_plane` with a hash-bound `face_polygon`,
two corresponding `finger_points` and the retained RGB-D observation. It imports
`measure_body_plane.fit_observed_plane` and native hub depth sampling; it never
uses refused camera-to-robot extrinsics. Output is the acute 3D line/plane angle,
surface fit, depth samples and overlay. Hidden fingertips are null, leaving the
angle unknown. This extension requires NumPy in addition to Pillow. The grasp
flow invokes it automatically before final approach and closure.

For this grasp flow, the operator accepts approximate visual parallelism.
The exact-image selection records `approximately_parallel` and its
`parallelism_evidence`; both actual fingertips must be visible to judge it.
Depth and numerical angle are supporting evidence and may remain unknown.
Do not demand a particular angular tolerance or keep rotating after the
current orientation has been accepted. Contact and attachment still require
their separate actual-image reviews inside the grasp flow.

Review both landmark choices on the overlay before using the angle. Parallel
projection is a useful orientation cue, not proof of depth overlap, 3D alignment,
clearance, support contact or a grasp. The measured screen angle is not a wrist
roll command. No universal angle threshold is imposed and no pass is generated.
The JSON deliberately reports `alignment_verified=false` and `grasp_verified=false`.

When this overlay informs a grasp, review each actual fingertip against its
intended opposing sidewall separately. Record one-sided top/rim contact as such;
do not infer that the other finger is positioned from a midpoint or line angle.
An arm-load rise cannot identify which finger touched. Image overlap alone does
not resolve depth; if the sidewalls or distal tips are hidden, keep that part of
grasp readiness unknown. Labowner's 2026-10-17 correction identified right-finger-only
contact after an aligned approach; closing there was empty and displaced the flask.

For live manipulation, follow the active workspace's lease, fresh observation,
calibration and native motion guards. Historical pictures are useful for
explaining the cue, but cannot authorize a new descent. A photo annotation
request by itself does not request arm movement.

## Fast start in a new place

1. Save one appropriately oriented image and identify the actual face/fingers.
2. Mark four face corners and two corresponding finger points; save the hash,
   dimensions, coordinate space and landmark explanation.
3. Run the CLI/API, inspect the two lines, and retain the source and report.

No camera transform, named camera, tag, robot model, fixed crop or site coordinate
is required. Landmark identity and perspective remain scene-dependent. The
initial bottom-face overlay was visually accepted by labowner on 2026-10-17;
the added finger landmarks remain manually selected, not an automatic detector.
This skill is software/visual review functionality, not a certified robot replay.

## Validation and example

`python -m pytest -q tests` passed 17 offline checks on 2026-10-17, including
angle symmetry, coordinate scaling, invalid selections, source byte preservation,
and dynamic crop bounds. Install pytest separately to run these checks.

[examples/selection.json](examples/selection.json) records the reviewed historical
bottom face and estimated fingertip landmarks. It only works with its exact
hash-matching source photograph; it is not a reusable target coordinate preset.
For those manually selected points the projected difference is 20.9 degrees.
This number depends on the selected landmarks and does not measure wrist rotation.
