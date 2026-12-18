---
name: saved-rgbd-correspondence-review
description: Inspect saved RGB landmarks and optional native depth cells without accessing or moving hardware.
---

Use `show_object_depth.render_rgb_detail` for a small-feature review. Supply
`observation` (a directory with `frame.npz` containing `rgb`, and `report.json`
containing `frame_s` and preferably `camera`), a new `output`, display rotation
clockwise in degrees (0, 90, 180, 270), and a display-pixel `crop`.
Optional `boxes` maps physical landmark names to display-pixel boxes.
The result returns image/report paths; `rgb-crop.png` retains the unannotated
nearest-neighbor enlargement. This is saved evidence, not a fresh capture.

Use `render_depth_detail` only when native depth-cell inspection is needed;
it additionally requires `depth` and `cap`/`body` sample boxes. Camera-axis depth
is not table height, and a transparent-object pixel may measure its background.
The original audit workflow is documented in README.md.

For combined review and an existing robot phase, use
`carry/right-bottle-from-reviewed-cap/right_capped_tube.py::detailed_phase`
with `detail_views`. It calls this renderer and the existing phase; RGB is its
default, with `mode: "depth"` available explicitly. This renderer makes no
robot calls and never changes camera calibration or authorizes motion.

## Hindsight

### 2026-12-04 — transparent hinged-lid inspection

The microtube closure attempt failed. Repeated depth-detail calls consumed turns
without resolving hinge identity; extra cap/body boxes were picked merely to
satisfy the renderer. Use RGB first for the hinge, lid edge, mouth and fingertip,
with independently named hypotheses in both camera views. Keep the full image
for whole-hand clearance. Low stereo residual and apparent single-view overlap
do not prove that the same physical feature was selected.

The depth renderer also titled every picture "side camera", including head and
phone5 observations. Titles now use saved camera metadata (or the observation
directory name when missing). RGB reports retain frame time, rotation, crop and
box provenance, and explicitly leave landmark identity unverified. RGB-only
frames work without depth. Offline tests check pixel preservation in all four
display rotations and compatibility with older cap/body arguments. No robot
success or new metrology accuracy is claimed.

## Verification and portability

Run `python -m unittest discover -s see/rgbd_correspondence -p test_show_object_depth.py`.
Requires NumPy, Pillow and OpenCV in the existing robot Python environment.
Camera names, rotations, crops and landmarks are inputs; this unit contains no
bench target coordinates. A useful crop still depends on the available image
resolution and viewpoint. Saved arrays may need archive retrieval after offload.
