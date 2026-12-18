---
name: multiview-snapshot
description: Capture current robot task camera views in one API call and review one combined image, retaining original pixels for contact and alignment detail.
---

# Multiview snapshot

## Hindsight

### 2026-12-12 — green_reset9

Use one snapshot per paused grasp review and return it with the motion receipt.
The wrist view distinguished the tube mouth from its hinged lid. A fixed view
across the fingers exposed jaw depth and the cable beyond the wrist crop.
After release, front and side established that green was empty even though the
tube had overlapped the hole while held. Keep a post-fold fixed snapshot for
the final rack check.

### 2026-12-12 — green_reset7: use each view for what it resolves

The initial front/side views already showed no tube lying across the green rack;
do not infer the earlier fallen tube's destination from that absence. Wrist
module established body grip and bottom entry; side resolved the final hole
(2,7), while the shallow-angle front view confirmed standing but gave an
ambiguous plane address. Full opening, 60 mm upward retreat and a post-fold
snapshot verified the tube remained independently supported. A native park
`reached=false` with 0.049 rad residual remained in the report despite the folded
image. No camera capability was missing and no capture-code change was needed.

### 2026-12-11 — green_reset5 overlapping clear tubes

The first pickup was misread as one tube despite multiple visible bodies.
Review the whole silhouette and hinged lids, including beyond both fingertips;
numeric stereo consistency does not replace identity review. The isolated retry
used wrist plus front to establish insertion before opening, then front/side
after parking to confirm independent standing at(0,3). The automatic module2
panel was passive evidence, not a reason to lease or move arm4. Use relevant
original panels and retain before/after images. No capture-code change or new
hardware-readiness requirement was established here.

### 2026-12-10 — body-grip retry: useful coverage before camera count

In `carry/right-bottle-from-reviewed-cap/body_pour_retry_20261210/`, repeated
arm3 wrist rotations produced end-on or clipped bottle views. Arm4's later
cross-view exposed the pads and tray interaction. Begin with the task cameras'
original edge pixels, then choose a viewpoint across the intended contact
surfaces and hanging cable. A second wrist is useful when fixed views cannot
provide that coverage, not a required second arm for every pickup.

The semantic point lookup selected other flasks/tubes; a depth point on an
opaque white surface did not resolve the bottle body centre. Frame agreement
does not establish landmark identity. Keep those two questions separate.
After the tray moved and disappeared, captures of other-table cameras did not
locate its landing. Follow the last visible motion into relevant floor/edge
coverage, and retain an unknown landing when the available views cannot see it.
The event clips captured approach and aftermath but missed disappearance.
No new camera-profile dependency or snapshot-code change was established here.

### 2026-12-10 — pouring: endpoint stationarity did not establish image freshness

In `carry/right-bottle-from-reviewed-cap/pour_20261210/`, front sometimes showed
an older arm pose while Orbbec and side agreed on the new pose, even with fresh
timestamps and `stationary=true`. Compare physical pose correspondence before
combining body-axis lines. Refresh the observation when views disagree, without
repeating motion; inspect the originals and retain which views support the
measurement. Do not interpret delayed camera imagery as bottle slip by itself.
The mixed-view 84.2-degree inclination was invalidated; agreeing Orbbec/side
lines later gave a 79.718-degree unsigned axis hypothesis, not proof of mouth-down.
Wrist motion and wrist-camera rotation do not measure the bottle's inclination.

Saved-image direction analysis in `cap/cap_rotation/review_body_vertical.py`
now retains endpoint stationarity as report metadata instead of refusing the
offline calculation. A false flag previously cost an unnecessary recapture;
a true flag did not resolve the delayed front view. This does not change capture
behavior or certify temporal correspondence.

### 2026-12-10 — an edge target disappeared despite many available cameras

In `carry/right-bottle-from-reviewed-cap/recover_edge_20261210/`, phone5 and
arm2's wrist initially saw a clipped blue cap beside the microscope; head did
not see that landmark. Inspect original edge pixels and the current wrist
view before attempting two-view correspondence. The runtime snapshot identified
module4 as arm2 and module3 as arm1; use the returned mapping, not a camera name
remembered from another arm or bench. Wrist RGB supplies visibility, not depth.

After the approach the tube was unlocated. Capturing every camera mostly added
views of the other table and did not reveal behind-base/floor space. Follow
the last sighting and the recorded motion, then choose a relevant new viewpoint;
do not infer an off-table fall from missing detection. Folding cleared the arm
but still did not establish the tube's location. Preserve that uncertainty.
The carry wrapper now omits extra snapshots after successful measurements that
already save their source images; motion outcome snapshots remain unchanged.
No new camera calibration or profile dependency was missing in this run.

### 2026-12-08 — second tube return: delayed views and oversized tool output

During arm4's failed return, immediate front/side images sometimes still
showed the preceding pose while the wrist view and measured feedback had
advanced. Timestamps and endpoint stationarity did not prove scene freshness.
When these disagree, refresh the existing snapshot and compare the originals;
do not repeat motion or add a fixed sleep to every call. This remains a camera
observation issue, not evidence that the native move failed.

One caller printed the entire image-bearing receipt with `text(result)`, flooding
the transcript with base64 and losing useful text to truncation. Read the text
block's snapshot/image paths and use the image viewer (or forward the image block)
instead. Keep JSON motion receipts on disk. The carry unit now prints concise
motion outcomes by default; this snapshot API continues returning its full images.

### 2026-12-08 — local publication in a restricted workspace

Python snapshot_all takes an arm name, not an Arm instance. Use a new output
directory for each attempt; a failed capture can leave its directory behind.
When local publication under state/analysis raises a permission or read-only
filesystem error, use public MCP snapshot_all and pass its saved receipt to
the caller. Do not repeat the preceding robot motion merely to retry capture.
The rack runner now performs this handoff automatically.

`unit_result_snapshot.js` composes the recurring unit-result/snapshot sequence
for actual trials. Do not use it during hindsight editing: new code has not
been tried physically and must not be given a worked result.

Use MCP `snapshot_all` as the default visual bench review (operator policy258).
It returns a labeled image block, image URL, original image paths, capture times,
timestamp spread and optional arm endpoint-stationarity check in one call.
Each frame also provides an `observation` directory with `raw.png`, `frame.npz`
(RGB, depth and intrinsics) and `report.json` for existing measurement/motion
review adapters. Supplying `arm` binds these observations to measured arm poses;
check freshness and stationarity before using them. This avoids a second capture
solely to obtain the same camera's depth or observation format.

```python
from hub.multiview import snapshot_all
result = snapshot_all(arm=arm_name)
```

For an established task, pass `cameras=required_camera_names`; any unavailable
required view fails the call instead of silently disappearing. Automatic discovery
records unavailable cameras; decide whether those views are needed for the task.
Optional `regions={camera: [x0,y0,x1,y1]}` adds original-pixel detail crops using
normalized coordinates in the RAW image, before registered display rotation.
Never select metric points from the reduced, rotated overview as raw pixels.

Inspect every panel together first. When a fingertip or target edge is too small
or hidden, inspect the saved original or a detail crop. Agreement in one view
does not override contradictory evidence in another. Camera timestamps differ;
parallel broker reads are not hardware synchronization. The stationary field
compares arm poses at capture endpoints, not continuous motion monitoring.
This API never moves the arm or changes camera calibration.

The compatibility CLI is `see/molmo_er_grasp/capture_views.py`; it now
calls this same API and always supplies `snapshot` in its report. Top-grasp
receipts reuse that sheet. Older offline `make_snapshot.py` remains available
to compose previously saved evidence without taking new pictures.

## Fast start in a new place

Call `snapshot_all(arm=arm_name)` with the runtime arm name. Check the selected
camera list and unavailable list, inspect all labeled panels, and retain the
required camera set for later alignment reviews. Camera identities and display
rotations come from the registry; no bench-specific transforms are embedded.
Rendering time does not measure model review speed.

## Search and capture in one call

The existing `see/molmo_er_grasp/capture_views.py` composition supports
`capture_and_find_api(..., query=..., search_first=True, cameras=...)`. It imports
the hub catalog search, then the shared snapshot API; both stages retain their
status, timing, measurements and image links in `capture_search.json`. Use this
for the repeated find_api -> snapshot_all sequence. The CLI is:

```sh
python see/molmo_er_grasp/capture_views.py --hub-root HUB --arm ARM \
  --find-api-query 'current task' --search-first --output NEW_RUN
```

Search-first captures under `NEW_RUN/views`; omitting the flag preserves the
older capture-first order and paths. All arm state and camera frames are read
at call time. Catalog failure is recorded and does not suppress the independent
camera diagnostic. No suggestion is executed, and image review remains required.

Live `search_capture419` on 2026-10-24 returned the catalog then three stationary
camera views in 2.985 seconds (search 0.677 s; capture stage 2.307 s). Twenty
robot-free capture/composition tests passed. This measures observation/search,
not flask transfer time.
