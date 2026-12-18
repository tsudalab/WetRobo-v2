# microscope_observed_free_space

**Status: in_use**

Read-only adapter microscope/microscope_free_space/model_scene.py composes the existing reconstruct-3d-scene pipeline, hub SAM, accepted camera transforms and scene_volume projective classification. Retains separate free/occupied/conflict/unknown cells and observed concave microscope surface; no motion code or new robot guards.

## Setup

Operator asked to use common sense to improve the current model. Saved capture02 was reused without robot motion. Parts masks03 identify base, illuminator column/arm, measured stage, eyepiece/objective, and Head RGB stage outline. Current pixel choices and structural hypotheses are run inputs in parts02.json, not code constants.

## Measured results

capture02 side/RealSense stage landmark heights187.17/181.27mm; median184.22mm, ray residuals6.03/0.39mm. Side RGB outline plus horizontal prior replaces misregistered Head outline; original SAM fills aperture, so explicitly reviewed inner polygon exclusion retains hole. Real complete run with review_regions03 succeeded; inspected3D and two RGB projections.9 robot-free tests pass.Original occupancy SHA256 unchanged. HTTP200 corrected viewer. No robot motion.

## Verdict

Useful display-only structural model. Base/column fits approximate; eyepiece depth mesh distorted;8mm thickness hypothetical; residual/paired landmarks not independent accuracy. Collision/motion readiness false. Flask placement remains incomplete.

## Earlier results and verdicts

- 2026-10-28 (labowner, results): Real run model04: 10 mm grid, 57x64x52 cells, free111025 occupied6552 conflict3114 unknown69005. Display ready, full-scene collision/motion readiness false. Four synthetic tests passed. Public viewer http://100.64.0.1:8766/. Park folded clear but reached=false residual0.0543rad; no payload. Retained head table fit 13.64deg despite separate live status1.73deg; side1.12deg and RealSense0.61deg with table-level difference22mm. Do not silently align these surfaces or promote depth to contact proo
- 2026-10-28 (labowner, verdict): Useful current observational space model; stage opening and occlusion remain represented. Not a verified collision map or grasp/placement result. Head depth inconsistency and cross-view offset need resolving for quantitative path clearance.
- 2026-10-28 (labowner, setup): User authorized empty-arm withdrawal to clear microscope view. Existing park_empty.py used public Arm.park on own lease, then multiview capture02. SAM overlays masks04 reviewed. RealSense reference and side depth used; Head depth excluded for this particular saved exposure. Native semantic build and MuJoCo export reused.
- 2026-10-28 (labowner, results): Real corrected viewer at http://100.64.0.1:8766/corrected/ HTTP200, systemd service active. Base/column/arm regularized with native fit objective improvements63.2%,30.3%,42.3%; residual known-free intrusion14.8%,30.4%,27.9% means display-only hypotheses. Column-to-base missing extension41.25mm is inferred. Stage observed plane184.27mm with8mm thickness hypothesis. Head RGB aperture mask good but cross-camera full-stage pose still mismatches after two landmark fit; candidate display=false/posi
- 2026-10-28 (labowner, verdict): Partial structural refinement available with corrected/measured/overlay controls; do not claim a calibrated full microscope or usable gripper route. Keep unresolved stage pose explicit and default to measured surfaces there. Two-point fit residual is not held-out validation. No camera transform or robot guard modified.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_free_space`; left behind: capture01/head/frame.npz, capture01/head/raw.png, capture01/head-raw.png, capture01/realsense/frame.npz, capture01/realsense/raw.png, capture01/realsense-raw.png, capture01/side/frame.npz, capture01/side/raw.png, capture01/side-raw.png, capture01/snapshot-1793175254292722997-head.png, capture01/snapshot-1793175254292722997-realsense.png, capture01/snapshot-1793175254292722997-side.png, capture01/snapshot.png, capture02/head/frame.npz, capture02/head/raw.png, capture02/head-raw.png, capture02/realsense/frame.npz, capture02/realsense/raw.png, capture02/realsense-raw.png, capture02/side/frame.npz).

## Update notes (from the weekly refresh)

- 2026-10-28 (review, from a session): (microscope_observed_free_space) tried: Visually reviewed model covered a 56×63×52 cm region with approximately 38 cm observed microscope height. The 10 mm display grid contained 111025 free, 6552 occupied, 3114 conflict and 69005 unknown cells. Existing 30 mm collision cells and 24-pixel support tiles resolved MuJoCo stack exhaustion; four tests passed and source was committed as f25801bf. Use for inspecting observed geometry and missing evidence; display resolution is not accuracy and full-scene motion readiness remains false.
- 2026-10-28 (labowner): what (as this caller put it): Existing reconstruct-3d-scene adapter now also composes part SAM, native fit_box_to_semantic_volume, semantic visual templates and topology-preserving mesh extrusion. Structural priors and dimensions are separately labelled from measured geometry; the source occupancy map remains immutable.
- 2026-10-28 (labowner): what (as this caller put it): Read-only adapter to native semantic reconstruction, with part-wise structural hypotheses and archived RGB stage triangulation. Entry model_scene.py complete --review-regions composes existing image detail crops and native completion.
- 2026-10-29 (review, from a session): (microscope_observed_free_space) in_use: The display model used flat-base and vertical-column priors and an approximately 184.22 mm stage height from two RGB triangulations. Nine tests passed and the viewer returned HTTP 200. Side silhouette projection improved, but hidden geometry and eyepiece distortion remained unresolved; stage thickness was hypothetical, and collision/motion readiness remained false. Use to inspect approximate microscope structure and projection consistency; do not treat the completed display model as certified free space. Use instead: Retain observed occupancy and unknown regions and independently valid
