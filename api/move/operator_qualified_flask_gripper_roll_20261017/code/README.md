# Side-camera flask stacking preflight

Initial read-only evidence captured 2026-10-17 in run01. Subsequent guarded
motion attempts are in run02 and have NOT completed the task.
The operator-directed wrist-roll continuation in run04 achieved an actual grasp
and lift, then returned the flask to the table. Stacking remains incomplete.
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

## Operator-directed wrist roll continuation, 2026-10-17

The operator identified a near-grasp photo and requested independent gripper
rotation with the right finger toward the arm base. `run03_roll_capability`
confirmed the ordinary public roll API was blocked by joint6's profile exclusion.
After the operator explicitly authorized qualification, the existing
`molmo_er_grasp/roll_api/commission_once.py` measured both small roll directions.
`qualified_roll.py` retained a measured +44.548 degree roll through the public
roll adapter; one partial turn stopped on a stale-start check and only its
measured remaining angle was retried. Every temporary capability registration
restored the original profile. No joint command, gain change, accepted camera
transform change, mount-reference change or actuator-guard override was used.
The old profile text saying joint6 is physically welded is contradicted by these
measurements; its default drive exclusion was nevertheless restored.

The first close at the reviewed photo pose was empty. Four local image-motion
samples after the new roll yielded rank3, held-out error0.514px and independent
actual image-goal error1.783px. Correcting the real image anchor toward the cap
produced a second close at opening0.372857 versus empty0.0014. `held_candidate`,
`lifted` and `payload_raise/observation` show the same small flask rising with
the fingers. Initial measured jaw lift was49.07mm; a further100mm upward carry
completed with tool and payload checks. This is a successful continuation grasp,
not a clean zero-pose replay or a completed stack.

The source-ray payload approximation did not fully contain the raised silhouette.
The next lateral dispatch was interrupted before movement. A15mm uncertainty
expansion and fresh whole-object silhouette intersection were reviewed. The
native label was updated with the held flask appearance; blockers previously
attributed to the scene included the carried flask itself. Remaining nearby
points belonged to the microscope stage. Fresh payload gaps varied around
10--21mm, and repeated horizontal/down-right preflights failed either ordinary
clearance or narrowly reviewed monotonic-retreat conditions. No lateral carry
or payload-retreat exception was dispatched. No placement endpoint or supported
stack was certified. `plan_payload_goal.py` is unexecuted diagnostic code.

Recovery reversed the just-traversed vertical route using public bounded
Cartesian moves, native path/articulated checks and contact-load guards, with
fresh side images after each. This recovery used visual review of the flask's
clear downward path rather than claiming the uncertain payload model was
certified. At4.11mm from the measured post-close supported flange pose, the
flask was visually on the original table. `release_supported_return.py` opened
over1second, and `table_release/observation` shows the flask left on the table.
No overhead camera was used. Parking and final state are recorded in run04.

Before another stacking attempt, resolve the carried-body geometry and the
stage-front clearance from fresh images. Do not replay saved photo coordinates,
roll angles, polygons or joint states in a rearranged scene. Reuse only validated
calibration and local motion maps in their observed region/orientation. All
raw frames and motion receipts remain available; no successful stack submission
has been made.
