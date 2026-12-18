# Reviewed object reconstruction API

One call performs capture/reuse, exact-frame calibration/depth diagnostics,
visual identification and part planning, SAM masks, visual mask correction,
native depth fusion, structural completion, cross-camera projection, and visual
model correction. Results include input hashes, model identities, decisions,
timings, masks, geometry, occupancy and interactive/static views. An unknown
class can remain an observed mesh; a missing object returns `not_found`.

```bash
python3 see/reconstruct-3d-scene/scripts/reconstruct_object.py \
  --target 'the object to reconstruct' \
  --hub-root /path/to/hub --scene-root /path/to/reconstruction-repository \
  --output /path/to/new-result --specialization auto
```

Omit `--capture` to use the hub's current multi-camera snapshot; supply
`--capture /path/to/saved-capture` to reconstruct exact retained RGB/depth pairs.
The archived age and robot state are reported. Neither option moves an arm.
The runtime hub and reconstruction repository remain external dependencies.
No fixed camera identity, scene coordinate, pose or object dimension is portable.

```python
from reconstruct_object import reconstruct_object

result = reconstruct_object(
    target="a microscope", specialization="microscope",
    capture=capture_dir, output=result_dir,
    hub_root=hub_root, scene_root=scene_repository,
    reasoner=my_visual_reasoner,
    max_rounds=3,
    completion_style="structural",
)
```

## Structural correction quality

Use `--completion-style structural` for the regularized, corrected display:
the visual reasoner identifies rigid parts, chooses boxes/cylinders/planes,
connects supported parts, and preserves apertures and gaps. The same option
works with `generic` and `microscope`. The default `observational` mode puts
more emphasis on the visible measured surface. Neither mode invents measured
dimensions or overwrites the measured free/unknown volume.

Optional `--style-images RENDER.jpg` supplies an example of the desired visual
regularization. Its geometry, dimensions, camera calibration and poses are not
transferred to the new scene. Actual image selections come from the input
photographs. Thin plates and holes receive magnified raw/mask images during
review; corrected coordinates still refer to the full raw image.

For an already reviewed capture, `--reviewed-plan BUNDLE.json` can start from
the good part annotations while rerunning SAM, native fitting and landmark
measurement. This is useful for reproducing a manually corrected result through
the same end-to-end API. It is **not** evidence of automatic part discovery.
The bundle has `image_sha256` for every camera and either a standard `plan`, or
the native adapter inputs `selection`, `parts`, `object`, `review`, optional
`specialization`, and optional `landmarks` with `landmark_part`. File paths are
resolved from the invoking working directory. Saved geometry and old landmark
heights are never imported. If the image hashes differ, the API automatically
replaces those old annotations with a fresh visual plan.

```bash
python3 see/reconstruct-3d-scene/scripts/reconstruct_object.py \
  --target 'the microscope including its stage and illumination' \
  --capture CAPTURE --output RESULT --hub-root HUB --scene-root SCENE_REPOSITORY \
  --specialization microscope --completion-style structural \
  --style-images CORRECTED_STYLE.jpg \
  --api-query 'structural object reconstruction' --api-search-first
```

`reasoner(stage, images, context) -> dict` may call any model. The built-in
`ClaudeSceneReasoner` uses the hub's configured model and image Read capability;
no actuators or shell execution are exposed to it. Calls are retained under
`reasoning/` with image SHA256 values and raw replies. Stages are `plan`,
`plan_repair`, `mask_review`, and `model_review`. The requested structured
response schema is in each context. A review can provide a complete revised
plan, which the pipeline resegments and remeasures. `--max-rounds` controls
the iteration budget; it is not a robot limit. `--resume` only reuses a prior
plan if target, completion style and all image hashes match; measurements and
reviews rerun. The latest proposed mask/model repair is retained even when a
later geometry stage failed.

The microscope profile adds reasoning about base contact, columns, illumination,
the stage plane, apertures and the space between optical components. It does
not assume every microscope has the same arrangement. Other classes use the
same measured mesh, box, cylinder, plane and RGB-outline families. Different
parts may use different measured cameras. New knowledge belongs in
`object_profiles.json`; new geometry families should extend the canonical scene
implementation instead of forking it here.

`pipeline.json` has `display_complete`, `partial`, `not_found`, or `error`.
`display_complete` means the visual reviewer accepted the display; it does not
mean physical dimensions have been independently verified. Read the mask and
model issues even for accepted displays. Partial geometry and every failed
stage remain inspectable. This API always returns `motion_ready=false` and
`collision_ready=false`; measured and inferred data stay distinct. Transparent
surfaces, black surfaces, small parts, occlusion and conflicting views can
require additional observations. An arbitrary object name is supported, not
a guarantee of a complete accurate solid for every material and viewpoint.

Plans may only use the declared structured fields. Unsupported instructions
such as a prose `depth_policy` trigger schema repair instead of silently doing
nothing. The `note` field records uncertainty but has no geometric effect.
Optional `plane_landmarks` on horizontal parts are matched normalized pixels
from at least two accepted camera views. The pipeline calls the existing RGB
triangulation adapter, records its residual and candidate verdict, and uses a
usable height only as a labelled correspondence hypothesis. It never adjusts
the camera transform to make an object fit.

`parts.npz` contains named triangle meshes. `space.npz` keeps free/occupied/
conflict/unknown observations separately. `projection-<camera>.json` measures
silhouette agreement with SAM; it is not physical ground truth and can be
affected by occlusion. Rendering a completed shape never marks unseen volume
as free. Hosting is separate: serve the output directory with the lab's existing
viewer service rather than an ephemeral shell server.

## Test multiple objects

```bash
python3 see/reconstruct-3d-scene/scripts/reconstruct_object.py \
  --cases cases.json --capture CAPTURE --output RESULTS \
  --hub-root HUB --scene-root SCENE_REPOSITORY --jobs 2 --max-rounds 3
python3 -m unittest discover -s microscope/microscope_free_space -p 'test_*.py' -v
```

Each case has a unique `id`, a `target`, and optional `specialization` or capture
override. Every case uses the same public API and appears in the generated
comparison page. Include different shapes/materials and a missing-object
negative control. Offline tests verify topology, camera coordinates, native
primitive family, missing evidence, source immutability and failure reporting;
they do not substitute for real-image trials.

Combine independently completed runs into one comparison page without calling
the cameras or LLM again:

```bash
python3 see/reconstruct-3d-scene/scripts/reconstruct_object.py \
  --collect-results RESULT_ONE RESULT_TWO RESULT_THREE --output GALLERY
```

Use `--api-query 'what to discover next'` to include the hub's existing API
search after modelling in the same returned receipt. Results are discovery
only; no discovered tool is automatically executed. `--api-search-first` moves
that same call before modelling. Collection also accepts `--api-query` and
`--hub-root`, and saves discovery results beside the benchmark receipts.

Retries preserve prior `pipeline.json` receipts under `history/` and use new
round directories, so a prior review's image hashes do not point to overwritten
renders. Final-review timeouts retain completed model links with a `partial`
status, a pending review, and the provider error.

## Fast start in a new place

1. Make the existing hub snapshot and native reconstruction dependencies work.
2. Supply the target description and select `auto` or the microscope profile.
3. Run one call, inspect mask overlays, measured versus inferred geometry and
   the other-camera projections. The report lists actual stage times.
4. Reuse the API with a different object and viewpoint. Retain difficult cases
   as `partial` with evidence instead of tuning a permanent scene coordinate.
