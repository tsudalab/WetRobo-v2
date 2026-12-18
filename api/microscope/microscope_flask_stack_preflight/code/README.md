# Side-camera flask stacking preflight

Read-only evidence captured 2026-10-17. No lease or actuator command was issued.
User asks for the small flask "on the floor" to be placed on the flask on the
microscope. The visible candidate is lying on the bench, not the room floor;
source identity remains pending the user's answer. Overhead camera is excluded.

Native side calibration remains registered, with passing physical checks.
Fresh tag anchor comparison reports 0.8 mm translation and 0.07 degrees rotation.
Neither the visible small candidate nor the destination flask has a visible tag.
Tag 11 belongs to the large foreground flask and must not select the source.

SAM/depth cannot certify either transparent support surface. The candidate cap
mask was flagged see-through. The destination mask spans 394.6 mm in depth,
including background, so its centroid is not an object position.

`run01/support_selection.json` was reviewed against `base/upright.png` and
`targets_crop.png`. Existing `../microscope_to_table/stage_depth.py` measured
28.75 mm apparent body height from the selected silhouette and stage regions;
pooled support offset MAD is 4.01 mm. This is an edge-correspondence hypothesis,
not proof of a horizontal support surface or a safe stack footprint.

Existing `../microscope_to_table/preview_reach.py`, with 128 spherical axes and
configured-home hypothesis, found 7 numerical public-API poses at that edge.
This checks neither payload collisions nor a complete transfer route. It grants
no motion authority. Do not acquire or move until source identity is resolved;
then reacquire imagery, measure source and destination support overlap, plan
both pickup and placement, and freshly audit actual measured starts.

Reusable code is in `experiments/position_calibration/empirical_motion.py`
(capture) and `experiments/microscope_to_table/{inspect_roi,stage_depth,
preview_reach}.py`. No new motion method or successful stacking is established.
