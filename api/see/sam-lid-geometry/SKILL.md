---
name: sam-lid-geometry
description: After SAM gives mask candidates for a round lid or cap, fit each mask (centre, radius, roundness), choose the lid (blue cross mark, nearness to where it was, score), and crop an enlarged region around coarse candidates to segment again and map the result back to the full frame.
---

# sam-lid-geometry — choosing and measuring a lid among SAM's masks

These helpers came with the SAM protocol from the kit's rollout code (they were in hub/rt/sam_segmentation.py from
2026-10-24). Nothing on this bench calls them as of 2026-12-11; they became a unit because they are a way of seeing,
which a better way may replace (docs/OPERATIONS.md, "What goes in hub/"). The protocol itself (requests, responses,
`SamSegmentationClient`) stays in the hub; for text prompts use the hub's `segment.segment_text` / the `marks` tool.

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/see/sam-lid-geometry")   # or your workspace's see/sam-lid-geometry
import sam_lid_geometry as g
geo = g.mask_geometry(mask)                     # centre_px, radius_px, contour, area_px, circularity (1 = a disc)
got = g.choose_lid_candidate(result.candidates, image_bgr=bgr, previous_center_px=last)   # (candidate, geometry)
roi = g.compute_candidate_roi(result.candidates, full_shape_hw=bgr.shape[:2], padding_px=24, scale=4)
crop = g.extract_enlarged_roi(bgr, roi)         # the region around the coarse candidates, 4x; segment it again, then:
full, how = g.remap_segmentation_result_from_roi(result_on_crop, roi)   # candidates back in full-frame pixels
```

`choose_lid_candidate` keeps masks rounder than 0.20 that cover 0.2-35 % of the picture and ranks them by: holding
a blue cross mark (`detect_blue_cross_centers`), nearness to the last centre, SAM's score, then roundness. Without a
last centre the score decides, so a round lid can lose to a higher-scored bar (see `test_sam_lid_geometry.py`).

## What is known

- Not tried on this bench's caps since the kit days; check its choice against the picture (`render_segmentation`).
- Tests: `test_sam_lid_geometry.py` (no robot, no SAM server).
