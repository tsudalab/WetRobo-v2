# Side-camera flask stacking preflight

## Per-finger review continuation, 2026-10-17 (run08)

**Final evidence supersedes the provisional destination:** after parking the
empty arm, `run08_finger_review/final_stage_detail.png` shows no identifiable
destination flask on the visible microscope stage. The operator was asked
whether it remains there. Earlier stage/edge measurements and paired-goal
searches are unconfirmed hypotheses, not a verified placement goal. Reestablish
destination identity before any further placement. No motion toward that goal
or stack release was dispatched. Native park left the empty arm folded and
stationary but returned `reached=false` with 0.0539 rad worst residual; do not
claim exact zero or blindly repeat the stalled correction.

The operator's one-contact correction was applied before closure. The initial
right-finger-only cap overlap was left open; after a measured 50 mm retreat,
the gap was corrected at fixed physical height and both finger/object sides
were reviewed separately. Bounded descents retained their native classification:
load events were not called table contact. The single 1-second close reached
0.378571 opening against the 0.0014 empty reference. Actual side images verified
the same flask rising by 49.568 mm, then an approximately 70 mm outward carry
and return. `run08_finger_review/grasp_review.json` links the evidence.

The local probe missed its 2 px criterion at 2.536 px. The existing <=3 px
exception was confined to the 40 mm hover; this is not a calibration success.
All native actuator guards and accepted transforms/profile values were retained.

Stacking remains incomplete. A 100 mm upward carry was refused before dispatch
at the wrist limit. A rigid-attachment level-hover hypothesis required flange z
at least 1.12816 m against the 1.102 m workspace bound. This is numerical evidence
under uncertain source/destination metrology, not a universal impossibility proof.
The flask returned to within approximately 2 mm of the actual post-close pose,
was visually supported, released, and remained on the table as the empty hand
retreated. Fresh alternative grasp/placement searches and rejected preflights
are preserved in the same run. Do not mistake a numerically valid endpoint for
a validated carried-object route or supported placement.

The reusable per-finger review and bounded correction method is shared as
`per-finger-contact-reviewed-cap-grasp`, with code in
`experiments/finger_contact_review/`. It is a successful grasp continuation,
not a completed stack or zero-pose replay certification.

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

## Body-grasp/contact continuation, 2026-10-17 (run05)

The operator explicitly allowed descent to tabletop load and a body grasp with
the tool pointing down. Side camera only was used. The current native side
registration passed its physical check; no transform or mounting record changed.
The fresh source support/silhouette estimate was 24.39 mm body height, with a
4.21 mm edge-correspondence residual; this remains a hypothesis for a distant
hover. A true-down public approach reached 0.4 degrees pointing error.

The first local image collection stopped before an upward move at joint5's
configured 1.2 rad limit. `collect_empirical.py` and its workflow now accept
explicit bounded signed excitation lengths, retaining the original defaults.
A smaller 30 mm outward / 25 mm down / 25 mm transverse collection completed
after one fresh-depth recheck. Its independent held-out error was 1.613 px, but
the physical image-goal error was 2.241 px: the 2 px calibration experiment did
NOT pass. One explicitly reviewed body-hover approach accepted up to 3 px only
with at least 30 mm standoff; the default criterion and all actuator guards
remain unchanged. This exception is not a successful calibration or a grasp.
The map is no longer applicable after the later wrist roll.

`body_contact.py` invokes only native bounded contact-search APIs, saves settled
side evidence and preserves refusals. Pose-bound exact-pixel reviews identified
visible tabletop points left in the obstacle cloud; the full native articulated
path was re-audited after each review. No equipment points, camera transforms,
native margins, torque limits, tracking, workspace, or lease guards were removed
or changed. Archives, hashes, fresh views, and individual classifications are in
the run directory.

Two approximately 25 mm bounded descents completed without a detected load
event. A later 15 mm request stopped after 0.341 mm as
`load_event_unclassified`. Closing over 1.005 s reached the empty baseline
0.001429; the image showed no grasp and a small source displacement. After a
vertical retreat and a lateral correction, another descent stopped after
3.883 mm with predicted finger/support separation 28.99 mm. Neither establishes
table contact.

At a clear hover, two positive wrist qualification trials were refused by the
native adapter: measured isolated responses were +0.03791 and +0.00757 rad,
with endpoint-correction failure then insufficient progress. Live status showed
CAN up and stationary feedback. A negative trial passed at -0.04422 rad. The
already operator-authorized temporary capability workflow then completed a
-60 degree public roll (0.383 degree residual), restoring the original drive
profile every time. No direct joint command or gain change was issued.

After changing the opening direction, another native descent stopped after
1.422 mm as `load_event_unclassified`; predicted lowest-finger height was
28.09 mm with 9.4 mm calibration uncertainty. The signed joint2 load change was
+0.662 Nm, but near-support evidence was false. Contact with the body/rim versus
controller/friction effects remains unresolved. Further pressing was stopped;
there was no second close, no lift, and no stack in run05. Final retreat,
parking, and release are recorded separately in this run.

Before continuing, distinguish the repeated early load events from actual
object/table contact using matched free-motion evidence and the actual finger
footprint. Do not rename these events as table pressure or replay the stale
source pixels. The successful cap grasp/lift from run04 remains a different
continuation result; run05 does not certify a body grasp.

### Subsequent operator diagnosis

Labowner reviewed the run05 near-grasp photograph and identified the fingers
striking the flask on the tabletop as the reason the descent failed. This
operator visual diagnosis resolves the working interpretation toward object
contact; it does not relabel the original load detector receipts or establish
table contact. The suggested correction is axial gripper rotation at a clear
hover to place the fingers around the body, followed by fresh localization.
That corrected body grasp has not yet been demonstrated. Downward pointing is
now packaged separately in the shared API; see `skills/point-tool-down/SKILL.md`
and `experiments/tool_down_api/`.
