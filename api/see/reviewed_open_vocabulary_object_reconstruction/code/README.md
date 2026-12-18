# Microscope free-space observation adapter

For the complete open-vocabulary workflow, use
[`object_pipeline.py`](object_pipeline.py), also exposed by the existing
[`reconstruct-3d-scene` skill](../../skills/reconstruct-3d-scene/references/object-api.md).
It imports this adapter rather than duplicating segmentation, volume fusion or
completion. Visual LLM calls plan parts, review SAM masks, compare projected
models and return supported corrections. The `generic` and `microscope`
profiles share this implementation. See the skill reference for the single-call
API, batch testing, input provenance and the meaning of partial results.

## Structural-mode continuation, 2026-10-28

`--completion-style structural` integrates the earlier corrected display's
strategy in this same API: regular part hypotheses, support relationships,
separately measured plate height, and explicit aperture preservation. It is
available to generic objects and the microscope profile. `--style-images`
supplies visual quality examples only. `--reviewed-plan` imports prior part
annotations only when all saved image hashes match; otherwise the API makes a
fresh visual plan. Geometry and plane heights are always measured again.

The exact-image replay bundle `structural_reviewed_capture02.json` reproduces
the earlier microscope's three boxes and open stage through the public API,
with new SAM, fitting, RGB triangulation and reviews. This is reviewed-input
reconstruction, not automatic part discovery. The stage correspondence median
was again 184.22 mm; no stored height was replayed. Its 8 mm thickness remains a
hypothesis. The replay finished in 245 s with mask acceptance but an uncertain
final review: base/column/arm yaw consistency is unresolved. This is comparable
to the earlier manually corrected display, not a fully accurate microscope.

An independent automatic structural microscope trial identified regular parts
and repaired the aperture prompts using magnified images, but oversized pillar
and lamp boxes remain. Its final LLM review timed out after 300 s; the completed
geometry and error remain inspectable. It is not an accepted result.

The generic white-cap trial completed both mask and model reviews with `accept`.
It produced a circular 34 mm diameter, 23 mm height **hypothesis** from measured
front-surface points, with RealSense projected-mask IoU 0.842 and precision
0.991. These are silhouette metrics, not independent dimensional accuracy.
The reasoner excluded inconsistent side depth on its revision; the back half
and cylinder axis remain inferred. A subsequent public API replay, including
API discovery, SAM, measurement, completion and both reviews, succeeded in
73.2 s. Small-object previews now frame the displayed geometry rather than
distant background returns, and light-coloured primitives have visible edges.

The combined receipt is `validation-structural-20261028.json`; the comparison
page is `http://100.64.0.1:8766/api-structural/`. Thirty-two robot-free tests
pass. They include stale-annotation replacement, native landmark argument
compatibility, preserving the latest correction after a failed stage, raw
detail-image coordinates, and preview bounds. No robot or camera calibration
was moved or changed. Promotion evidence is the successful generic cap display;
automatic microscope correction remains experimental.

## Open-vocabulary API validation, 2026-10-28

The public skill entry was run on the archived `capture02` RGB-D set with live
SAM and the hub-configured visual LLM (`claude-fable-5-1`). Targets included a
microscope, transparent D-PBS bottle, opaque white cap, red C-clamp, thin black
tripod, and an absent yellow teapot. Target descriptions were inputs; the LLM
selected the image regions and parts. Both generic and microscope profiles used
the same pipeline. The absent target returned `not_found` without geometry.
All five visible targets produced measured geometry, occupancy, projections,
native semantic exports and visual review receipts, but remained `partial`:
no complete, metrically validated reconstruction is claimed.

The final collected receipts are in `validation-20261028.json`; the interactive
comparison is served at `http://100.64.0.1:8766/api-tests/`. The cases in
`benchmark_cases.json` can be replayed with `--cases` and any supplied capture.
This tests several object classes in one scene, not different benches or moved
objects. No physical ground-truth dimensions were available.

The trials exposed and corrected adapter issues: a cylinder being passed to the
box completion path; support connections assuming every support was a primitive;
parts being restricted to the reference camera; meshes with more than 100 faces
being omitted from projection overlays; a cylindrical schema reporting the
observed arc thickness as a second diameter; quantile statistics excluding rays
that the rendered mesh still retained; unsupported prose corrections being
silently ignored; and final-review timeouts losing completed artifact links.
The corrected projection is a triangle union, retaining real holes instead of
forming a whole-object convex hull. A cylinder's inferred axis still uses the
visible-surface median and is explicitly not independently fitted.

Remaining limitations are visible in the receipts: transparent and black
surfaces return background depth, thin parts have sparse observations, and
cross-camera projections disagree. In this retained capture, the side and
RealSense table heights differ by about 22 mm; that is a diagnostic, not a
calibration correction or an uncertainty bound. Missing microscope aperture
geometry and grazing-angle stage estimates are still unresolved. The API does
not repair these by making up a transform or filling unknown volume.

Twenty-six robot-free tests cover the input contract, unimplemented corrections,
absence, failures, archived evidence, independent part cameras, triangulation
hand-offs, native geometry families, topology and dense projection. Optional
LLM-supplied plane landmarks have adapter tests; no automatic landmark branch
was exercised by this batch. At this stage shared promotion of the new
orchestration was deferred until a positive reconstruction received a completed
visual review; the structural continuation above supplies that positive cap
result. General metric accuracy and the fully automatic microscope remain
experimental.

This is an adapter to the installed `reconstruct-3d-scene` skill, not a second
reconstruction implementation. `model_scene.py` imports hub capture/calibration
formats, `hub.segment`, `hub.vision`, `rollout.scene_volume`, and the existing
`src.build_semantic_scene.build`. It never commands robot motion.

The `segment`, `audit`, and `build` phases take a retained multi-camera capture,
reviewed image selections, and explicit output directories. The selections are
run data, not portable defaults. `build` returns the classified volume, image
links, calibration records, semantic model, MuJoCo export, interactive HTML,
static overview, and height slices. `audit` compares native plane fits in the
exact saved exposures; it does not change or replace camera calibration.

Example (replace paths with the current capture and reviewed selections):

```bash
python model_scene.py segment --hub-root HUB --scene-root SCENE_REPOSITORY \
  --capture CAPTURE --selection SELECTION.json --output MASKS
# Inspect the returned overlays before selecting masks for model completion.
python model_scene.py audit --hub-root HUB --scene-root SCENE_REPOSITORY \
  --capture CAPTURE --selection SELECTION.json --output AUDIT
python model_scene.py build --hub-root HUB --scene-root SCENE_REPOSITORY \
  --capture CAPTURE --selection SELECTION.json --masks MASKS --output MODEL
python -m unittest discover -s . -p test_model_scene.py -v
```

Configuration: `reference_camera`, its reviewed `table_point`, per-camera SAM
box/points/labels, optional `use_depth`, `voxel_m`, `surface_band_m`,
`roi_margin_m`, and `mesh_edge_m`. Optional `collision_voxel_m` and
`support_tile_px` control the existing semantic export, not robot motion.
No camera transform, object pose, robot pose, or object size is a code default.

The free cells are rays observed in front of a valid depth return. A surface
band is reserved around returns; unseen cells and contradictory camera votes
are distinct. No hidden microscope volume is completed with a solid box.
Transparent objects and black surfaces may produce misleading depth even when
the camera supplies a number. This is a display model, not a gripper-clearance
or collision certificate. The canonical builder's internal `collision_ready`
describes its own geometric export; the adapter's full-scene readiness remains
false because depth disagreement, incomplete coverage and gripper sweeps have
not been resolved. No robot guard or movement refusal is added.

## Real capture on 2026-10-28

The operator authorized withdrawing the empty arm. Public `Arm.park` folded it
beside the base, with a reported residual of 0.0543 rad (`reached=false`); fresh
`capture02` images confirmed the microscope opening became visible. The lease
was released after capture.

`masks04` was reviewed against the current RGB images. RealSense and side depth
were used in `model04`; Head RGB was retained as context. Despite a live status
check passing, the exact saved Head exposure's automatic table plane was 13.64
degrees from the runtime vertical, and its locally selected table fit produced
inconsistent heights in the earlier capture. Head depth was excluded for this
model without modifying its accepted transform. Side/RealSense plane angles in
the retained capture were 1.12/0.61 degrees; their table-height estimates differed
by about 22 mm. These are diagnostics, not calibrated error bounds.

The measured study region is approximately 56 × 63 × 52 cm, sampled with 10 mm
cells. It contains 111025 free, 6552 occupied, 3114 conflicting and 69005 unknown
cells. Cell size is not measurement accuracy. The microscope's observed mesh
spans about 38 cm in height, while its hidden surfaces remain unmodelled.

Four offline tests cover native pixel-centre mapping, single application of
camera transforms, conflicting observations, and occlusion behind a synthetic
depth surface. The native semantic builder and MuJoCo export succeeded after
using its existing coarser collision-cell and support-tile settings to avoid
the first attempt's MuJoCo stack exhaustion.

## What depends on this bench

This run uses fixed side and RealSense cameras and their accepted registrations.
Their viewpoints leave the back and underside incompletely observed. A new
scene needs fresh masks and RGB-D, a currently accepted registration, reviewed
table selection, and an audit of the resulting surfaces. Do not reuse this
run's pixel selections or infer a successful flask placement from this model.

## Viewer availability

The first foreground tool-session server was no longer listening when the
operator opened the link. The viewer is now managed separately by the user
systemd unit `labowner-microscope-model.service`, with `Restart=on-failure`, serving
only `model04` on port 8766. It is a transient service, not a boot-time service.
Status and logs are available with `systemctl --user status
labowner-microscope-model.service` and `journalctl --user -u
labowner-microscope-model.service`. A fresh request returned HTTP 200 for the full
12.8 MB HTML after startup. Static overview and slices are also served by the
existing monitor on port 8090 under `/analysis/labowner/`.

## Structural completion requested by the operator

`segment-parts` and `complete` extend this adapter by calling the existing
`fit_box_to_semantic_volume`, `_semantic_visual_parts`, and
`_extrude_surface_mesh` from the canonical reconstruction pipeline. Part masks,
shape priors and any reviewed correspondences are a caller-supplied JSON file.
The old catalog's fixed microscope dimensions are not reused.

```bash
python model_scene.py segment-parts --hub-root HUB --scene-root SCENE_REPOSITORY \
  --capture CAPTURE --selection PARTS.json --output PART_MASKS
# Review all the part overlays, including holes and occluding objects.
python model_scene.py complete --hub-root HUB --scene-root SCENE_REPOSITORY \
  --capture CAPTURE --selection PARTS.json --masks PART_MASKS \
  --source-model MODEL --output MODEL/corrected
```

Primitive dimensions come from part-specific measured points; native semantic
fitting penalizes intrusion into observed free voxels. A table-supported base,
vertical column, flat faces and a column-to-base connection are explicitly
structural hypotheses. The current column extension is about 41 mm. Residual
free-volume intrusion remains approximately 15–30% in the box hypotheses, so
these fits do not certify physical geometry despite looking more regular.

The stage retains its opening. The native ray-to-plane API projects the accepted
Head RGB silhouette onto the plane whose height comes from the side-view
reference depth; it never reads Head depth. Direct cross-camera placement did
not match the reference RGB, so optional **object-only** two-landmark alignment
uses native OpenCV similarity fitting. Its residual is a fit residual, not
independent validation; the selected correspondence and matrix are recorded in
`completion.json`. No camera registration is modified. The current stage's
8 mm extrusion is a labelled thickness hypothesis, not a measurement.

The real two-landmark candidate still extends beyond the stage in the reference
RGB. It is therefore explicitly `display=false` with `review_status=unresolved`
in this run, and only available as a labelled optional trace. The default model
retains the measured stage surface; its full top silhouette and aperture are
also shown in `outline_source.png` for inspection. Do not treat the small
two-point fit residual as accuracy or report complete stage registration.

Complex eyepiece and objective surfaces remain measured meshes. Unclassified
stray surfaces remain available in the original measured-point layer rather
than entering the corrected part model. The viewer has corrected, measured and
overlay buttons. `space.npz` is unchanged, and its SHA256 is recorded. Unknown
cells do not become free because a part looks plausible. All corrected models
retain `collision_ready=false` and `motion_ready=false`.

Seven robot-free tests cover the original projection/fusion checks plus an
aperture under planar regularization and extrusion, low-confidence and missing
observations, immutable source data, and RGB-only ray projection with landmark
alignment when the camera frame has no depth field.

## Continued stage correction (parts03)

The current published model supersedes the unresolved Head outline above with
the side RGB silhouette. The `triangulate` phase calls the existing
`triangulate_reviewed_point` on the exact retained capture, without depth for
the estimated landmark position. Two hypothesized stage-edge correspondences
gave heights 187.17 and 181.27 mm, median 184.22 mm. Ray distances were 6.03
and 0.39 mm; these are correspondence diagnostics, not physical accuracy.
Archive age is reported explicitly. Neither camera registration was changed.

`parts03.json` projects the side silhouette onto that horizontal plane. This
removes the severe Head-outline placement mismatch. Side and RealSense
reprojections are saved separately and visually reviewed. SAM filled the
elongated aperture, so a reviewed inner polygon in the original side RGB is
excluded; both original SAM and corrected masks are retained. This annotation
does not declare space below the aperture free. The 8 mm plate thickness and
incompletely visible edges remain shape hypotheses. The eyepiece depth mesh
still contains distortion and the base/column boxes remain approximate.

`--review-regions REGIONS.json` composes unchanged saved-image enlargement and
the selected phase through `inspect_and_model`, returning both sets of outputs
in `review_and_model.json`. Each region takes `image`, `box`, `output` and
optional `scale`; all paths and pixel selections are caller-provided. The lower
existing `inspect_image_region.py` is now importable; no implementation is
copied. A real run used `review_regions03.json` with `complete`, produced both
detail images and the updated display, and retained the original occupancy
SHA256 `75cab3b5800f5c02eee0d27e7a623266e53e784317163e4b9e333bf89e56189d`.
Nine tests now pass, including preservation of the original SAM mask when an
aperture exclusion is applied and propagation of scene verdicts through the
crop/completion composition. No robot motion is performed by this continuation.
