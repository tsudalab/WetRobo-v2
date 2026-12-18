# Continuation: body transport to microscope, 2026-10-25

The overall goal remains ten-second removal and replacement legs. No complete
ten-second leg has been measured. Do not count a requested three-second stream as
the duration of a complete transfer.

## Verified physical progress

`body615_approach` closed around the small flask body and `body616_lift` showed
the whole flask rising. `body617_stage_measure` measured opaque microscope-stage
points through accepted head calibration. Stage heights over the selected table
plane were 180.3–187.7 mm. Depth at the transparent held flask/cap returned the
background; its 50 mm held-cap height was an explicit planning hypothesis.

`body618_stage_preview` found the fixed-direction target invalid, without motion.
`body619` failed on a wrong input path before motion. `body620` found a valid
native candidate but 10.44 mm modeled jaw discrepancy exceeded its default 5 mm
criterion. For the inspected clear hover, `body621_stage_sequence` used explicit
15 mm jaw/command-adjustment hypotheses and imported the existing fitting and
move/capture APIs. The flask stayed attached above the stage. The fit composition
took 14.404 s; its lower move/capture composition took 10.188 s. These do not meet
the complete-leg goal.

`body622_stage_contact` descended 43.10 mm before an unclassified load event;
imagery still showed a gap. `body623_stage_contact` descended another 4.11 mm;
its load also relaxed after hold and did not independently establish support.
`body624_stage_seat` used standard public payload motion without changing load
thresholds; actual descent was approximately 7.8 mm of the requested 20 mm and
the native 12.41 mm endpoint residual stayed recorded as goal_unconfirmed.

`body625_support_review` showed the lower body/cap edge meeting the stage with
the footprint inside it. This was edge support, not a claim of a flat full face.
`body626_stage_release` opened through the existing reviewed-support release
API. The flask settled slightly and stayed on the stage. The lower receipt's
placement_confirmed=false was not rewritten. `body627_stage_retreat` raised the
empty hand about 50.7 mm; all-camera imagery then established the flask remaining
independently on the microscope stage. This is a verified placement, not yet a
fast repeatable transfer. Its retreat alone took 16.689 s.

## Regrasp and API use

The opening/release changed the body's attitude. `body628_stage_regrasp` captured
the current body face, returned needs_body_face_alignment, and made no motion.
Its original-pixel detail was returned inside TopGrasp; no separate audit command
was run. `body629_stage_alignment` was interrupted while awaiting the correction
selection, with dispatch_attempted=false. Inspection found its 10/15 degree
tilt arguments meant absolute inclination from down, not change from the current
approximately50degree body-carry direction. No motion was dispatched. The CLI
help now spells out this distinction.

`body630_stage_alignment` uses the existing --find-api-query composition, with
45/50/55degree absolute tilt hypotheses near the current direction. It imports
the existing pointing correction and retains fresh face reviews before approach.
One correction reached the 55degree candidate with reported 0.3degree tool-axis
error. Current images showed improved approximate transverse pad direction and
the flask staying on the stage. No closure has yet been performed in this run.
Consult its live receipt for subsequent approach and contact outcome; this note
does not pre-approve any subsequent image or motion.

## Software evidence and limits

The integrated action-detail path reuses face_alignment.render_alignment_detail
and audit_calibration_depth.pixel_zoom. The same receipt retains source hashes,
timestamps, camera, raw pixel box, measured results and published image links.
Existing search composition imports hub.apis.search. Use --find-api-query inside
the grasp call rather than issuing another manual search/grasp chain.

86 offline tests passed in 0.58 s across test_review_detail,
test_grasp_from_above and tests/test_face_alignment. An initial test invocation
used the wrong tests directory and ran no tests; the corrected invocation passed.
No new movement restriction, calibration transform or robot profile was added.
No promotion is claimed from tests alone. Runtime head/side calibration passed;
RealSense remains refused for robot transforms and is used for image review only.

## Continuation through table release

`body630_stage_alignment` closed with reported aperture0.4129 /28.8mm.
Its event review recorded no observed error, without asserting attachment.
`body631_stage_lift` verified the entire flask rising off the microscope stage in
all-camera imagery. Actual flange rise was approximately46.9mm, residual3.67mm,
axis error0.2degree; API16.881s. This is a successful stage-body regrasp, not a
ten-second removal leg.

`body632_table_measure` used the existing capture/review/measurement composition.
The current side frame measured a clear table destination and opaque near pad;
the narrow held-cap depth was background-contaminated and was excluded.
`body633_table_hover` remeasured these current selections and moved the pad toward
260mm above that table point with its existing native Cartesian path API. Actual
flask attachment persisted throughout. Total11.880s; lower move/capture9.148s.

`body634_table_contact` stopped after31.6mm descent with25.4mm lateral change,
reporting load_event_unclassified while images clearly showed free space.
`body635_table_lower` used standard public payload motion for180mm down toward
the clear table. Distance mode refused before dispatch because of the older
80mm wrapper constraint; existing waypoint mode performed the requested path.
No native guard or threshold was changed. The same call completed633's pending
event review without replaying633. Lower move/capture9.219s, whole API11.555s.
Current-pointing preservation does not preserve the entire payload attitude:
the flask became more oblique as the kinematic branch changed, although grasp
remained attached. Account for that envelope before a faster repeat.

`body636_table_contact` stopped after10.58mm with model finger height45.56mm,
again retaining unclassified load. `body637_table_seat` requested25mm down and
achieved roughly16mm vertical flange travel. Native residual10.77mm/axis5.3degree
remain recorded. Side and RealSense originals showed the lower body edge at the
table, below finger tips; head showed footprint inside the clear tabletop.
`body638_table_release` opened to0.9914 and the flask settled onto the table.
`body639_table_retreat` is the subsequent independent-retention verification;
consult its receipt and actual images rather than assuming the commanded move
or release established the final state.

The639 image was inspected: the flask remains independently on the table with
the hand empty above it. Comparing638/639 shows it tipped from edge support onto
its side and shifted laterally during release/retreat. This is a placement
stability failure, despite ending on the table. The existing639 event-only
resume recorded kind=toppled with the actual image timestamp; no extra motion
or duplicate event was dispatched. The clip buffer may no longer include that
timestamp, so the recorded event is not proof of complete video coverage.
The639 empty retreat took9.998s overall /7.573s lower move/capture. It is not a
ten-second removal leg. Current measured endpoint was
ee[0.1739,-0.1028,0.8752], q[-0.90947,1.45677,-0.33807,-1.17082,-0.66612,-2.07377],
aperture0.9914; these are evidence only, not a replay target. Reobserve the moved
flask before the next grasp.

The top-level TopGrasp snapshot was found to retain pre-close imagery while
review_detail correctly used post-close imagery. The existing attachment helper
now forwards the post-close overview and omits a missing one rather than showing
stale evidence. The actual630 event-only resume exercised the change without
another motion or event.87 grasp/detail/alignment tests and71 additional
lower-adapter/geometry tests passed. CLI help now says pointing tilts are absolute
from runtime down. Method grasp_from_above was updated and its skill code imported;
directive119 was acknowledged after630 used the integrated search/action path.
