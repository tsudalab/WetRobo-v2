---
name: multiview-snapshot
description: Capture current robot task camera views in one API call and review one combined image, retaining original pixels for contact and alignment detail.
---

# Multiview snapshot

## Hindsight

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

## The table's other cameras with every one-camera picture (2026-12-16)

`table_sheet.py` → `sheet(camera)` gives one small JPEG of every other camera that sees the same table, from the
broker's newest frames (upright, named, with each frame's age; a camera with an error or a frame older than 30 s
is left out and named with the reason). The hub puts it before the picture in the reply of every tool that
returns one camera's picture (`look`, `capture`, `locate`, `marks`, ...), so nothing has to be called: look at it
for what the asked camera hides. `table_views=false` in the call leaves it out; so does
`"table_views_with_pictures": false` in the site's settings. It is for noticing, not measuring.
