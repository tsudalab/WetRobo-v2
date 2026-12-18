# Side-camera flask stacking preflight

Initial read-only evidence captured 2026-10-17 in run01. Subsequent guarded
motion attempts are in run02 and have NOT completed the task.
User asks for the small flask "on the floor" to be placed on the flask on the
microscope. The visible candidate is lying on the bench, not the room floor;
the user confirmed this tabletop source. Overhead camera is excluded.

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
no motion authority. Before any resumed attempt, reacquire imagery,
measure source and destination support overlap, plan
both pickup and placement, and freshly audit actual measured starts.

Reusable code is in `experiments/position_calibration/empirical_motion.py`
(capture) and `experiments/microscope_to_table/{inspect_roi,stage_depth,
preview_reach}.py`. No new motion method or successful stacking is established.

## Actual trial outcome

`run02/review.json` records the guarded attempts. One close was empty. A later
approach touched and shifted the source on the table; no close followed that
displacement. The empty hand retreated approximately 48 mm vertically without
a load fault. No object lift, carried-object route, stack contact, or supported
release has been demonstrated. Original source pixels are stale.

The local image-motion fit has rank 3 and a 1.791 px held-out error. An independent
free-space probe reached its image goal within 0.959 px; its measured-feedback
prediction error was 2.143 px. These validate motion of tracked housing features,
not depth alignment of fingertips and cap. Near-grasp tracking error grew to
3.233 px. The 21.085 mm source body height and cap height remain hypotheses.
Two native stationary mounting diagnostics returned 55 and 60 degrees, versus
the registered 42.104 degree reference. Neither candidate was registered; no
camera transform or mount reference was changed.

`paired_reach.py` and `level_destination.py` test numerical endpoint reachability;
`support_footprint.py` tests manual contour hypotheses. A nearly level final
pose did not ensure a level elevated approach. `audit_source_hover.py`,
`prepare_aperture.py`, and `image_approach.py` retain guarded execution receipts.
Use current robot facts, accepted calibration, measured pose, own lease, and
fresh source observations rather than replaying recorded coordinates.

Before resuming, establish actual fingertip/cap overlap including depth, then
validate an attached-object route and support footprint. This is an interrupted
experiment, not a proven skill or a successful clean replay.
