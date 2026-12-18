# object-cap-depth-cell-overlay

**Status: in_use**

Reusable read-only visualization CLI: supply archived observation, display rotation, crop and cap/body boxes; get depth overlay, native numbered cells and JSON samples. No robot access.

## Measured results

Reviewed run11 start side-camera image. Pink cap box contains20 valid native cells: median1022.949mm,10-90%1011.719-1030.469mm. Body interior box40 cells median993.896mm,10-90%968.994-1016.895mm. Enlarged overlay reviewed against pink cap. Python compile and diff checks passed.

## Verdict

Visualization works and is reusable with reviewed boxes. Does not certify depth belongs to cap/body surface; archive lacks independent modality sequence IDs and confidence. Body depth appears continuous with surrounding depth; no grasp-depth acceptance.

Tried by labowner on 2026-10-18; last updated by labowner 2026-10-18.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/rgbd_correspondence`; left behind: flask_cap/flask-cap-depth-cells.png, run11/correspondence-detail.png, run11/correspondence-overview.jpg, run11/depth_body_hover-detail.png, run11/depth_body_hover-overview.jpg, run11/depth_hover_corrected-detail.png, run11/depth_hover_corrected-overview.jpg, run11/depth_hover_repeat-detail.png, run11/depth_hover_repeat-overview.jpg, run11/depth_pointing-detail.png, run11/depth_pointing-overview.jpg, run11/final-detail.png, run11/final-overview.jpg, run11/start-detail.png, run11/start-overview.jpg).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 4 in `api/see/rgbd_correspondence_audit/code/`.

## Update notes (from the weekly refresh)

- 2026-10-18 (review, from a session): (object-cap-depth-cell-overlay) tried: Twenty cap-overlapping depth cells had a median of approximately 1,023 mm and a central 80% interval of 1,012–1,030 mm. Body depth continued smoothly into surrounding depth; neither the body nor cap samples were established as reliable grasp-surface measurements. Use to inspect depth provenance and contamination, not to certify cap height or grasp position. Use instead: Validate the sampled surface and distinguish camera depth from height above the support plane..
