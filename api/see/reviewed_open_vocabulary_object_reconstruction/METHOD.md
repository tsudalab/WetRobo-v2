# reviewed_open_vocabulary_object_reconstruction

**Status: in_use**

One read-only API in the existing reconstruct-3d-scene skill: current/saved multi-camera RGB-D, exact-frame depth audit, injectable visual LLM object/part planning, native SAM, mask review/correction, native semantic volume and MuJoCo export, measured/inferred part completion, triangle projections, LLM model review/correction, optional existing hub API search before or after, and batch/collected evidence gallery. Generic and microscope profiles share the implementation. Entry: see/reconstruct-3d-scene/scripts/reconstruct_object.py.

## Setup

Public see/reconstruct-3d-scene/scripts/reconstruct_object.py on retained real capture02; no robot motion or calibration changes. Native scene repository and hub APIs reused. Source commit ca333586.

## Measured results

32 robot-free tests pass. Generic white-cap structural run completed mask/model acceptance; a fresh API replay including api_search, SAM, measurements, geometry and both LLM reviews took 73.24 s and returned display_complete. RealSense silhouette IoU 0.84247, precision 0.99137; inferred cylinder about 34 mm diameter and 23 mm high, not ground-truth dimensions. Reviewed microscope annotations remeasured three boxes and an aperture-preserving stage, triangulated median height 184.22 mm, finished in 245.26 s; final status partial due base/column/arm yaw inconsistency. Fully automatic microscope built geometry but oversized pillar/lamp remain; final review timed out at 300 s. Full prior trials and this comparison are retained.

## Verdict

Use structural mode for corrected display quality. Verified positive scope: generic cap display and remeasurement of reviewed microscope structure. Do not claim fully automatic accurate microscope reconstruction or any motion/collision readiness. Reviewed seed replay is distinct from automatic discovery. Evidence: microscope/microscope_free_space/validation-structural-20261028.json and model04/api-structural/; live comparison http://100.64.0.1:8766/api-structural/.

## Earlier results and verdicts

- 2026-10-28 (labowner, results): 26 offline tests pass; public CLI and existing skill validation pass. Six real-image cases: microscope, transparent D-PBS bottle, opaque cap, C-clamp, black tripod all generated 3D artifacts and final reviews but returned partial; absent yellow teapot returned not_found without geometry. Final source-camera silhouette IoUs: microscope RS 0.557/side 0.318, bottle RS 0.808/side 0.359, cap RS 0.804/side 0.182, clamp side 0.527/RS 0.215, tripod RS 0.102. These measure consistency against SAM, not gr
- 2026-10-28 (labowner, verdict): Experimental orchestration works and exposes failures; arbitrary object labels are supported, complete accurate solids are not established. Transparent/black depth, grazing stage views and cross-camera disagreement remain. No positive case reached display_complete, so new orchestration is not promoted. Head depth is not repaired or substituted; no collision or motion authority. Geometry/timeout evidence is retained and unknown stays unknown.
- 2026-10-28 (labowner, setup): Existing hub vision/segment/multiview/apis, canonical /home/user/src/google/robot reconstruction modules, and hub-configured claude-fable-5-1 with image Read tools. Read-only archived capture02; no lease acquired or arm motion. Inputs and providers are parameters, no poses or per-object dimensions are defaults.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_free_space`; left behind: capture01/head/frame.npz, capture01/head/raw.png, capture01/head-raw.png, capture01/realsense/frame.npz, capture01/realsense/raw.png, capture01/realsense-raw.png, capture01/side/frame.npz, capture01/side/raw.png, capture01/side-raw.png, capture01/snapshot-1793175254292722997-head.png, capture01/snapshot-1793175254292722997-realsense.png, capture01/snapshot-1793175254292722997-side.png, capture01/snapshot.png, capture02/head/frame.npz, capture02/head/raw.png, capture02/head-raw.png, capture02/realsense/frame.npz, capture02/realsense/raw.png, capture02/realsense-raw.png, capture02/side/frame.npz).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 87 in `api/microscope/microscope_observed_free_space/code/`, 63 in `api/carry/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-10-28 (labowner): what (as this caller put it): Existing reconstruct-3d-scene API now includes observational and structural completion styles, optional visual quality examples, exact-image reviewed annotations, raw detail crop review, SAM, native measured volume and primitive completion, RGB plane landmarks, visual model review, and composed hub API discovery. Generic and microscope reasoning use one implementation.
- 2026-10-29 (review, from a session): (reviewed_open_vocabulary_object_reconstruction) in_use: {'initial_archived_trials': 'Six real-image cases: five visible classes returned partial geometry; the absent teapot returned not_found. No positive case passed final display review. Source silhouette IoUs ranged from 0.102 to 0.808; cap IoU was 0.182 in side versus 0.804 in RealSense. Twenty-six offline tests passed.', 'structural_iteration': 'Reviewed microscope reproduction took 245.26 s and preserved the aperture, but independently fitted base, column and arm yaw remained uncertain. Automatic microscope reconstruction retained oversized parts and encountered a 300 s final-review ti
