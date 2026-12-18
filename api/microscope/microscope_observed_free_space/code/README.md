# Microscope free-space observation adapter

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
