# Measured continuation, 2026-10-25

The ten-second-per-direction goal remains incomplete. No successful grasp or
transfer is claimed in trials549–578. Existing files contain the native receipts.

Close552 (0.4s ramp /0.4s feedback) closed empty at0.0014 and displaced the small
flask from the microscope stage to the table. A dropped event was recorded.
Close572 (0.4s ramp /0.8s feedback) closed empty at0.01 and displaced/tilted the
tabletop flask again. A missed_grasp event was recorded; no lift followed either.
Open_retreat574 left the hand open/empty above the supported flask. Local575 is
only a head-camera baseline: no local calibration collection or motion ran.

The operator corrected the omitted face alignment. Reused inspect-grasp-alignment
and align-grasp-direction **inside TopGrasp**, instead of continuing direct
move_reviewed/close_reviewed calls. Face577 current-pose review selected the actual
pink cap FRONT interior; the initially hidden opposing tip was null. An explicit
-45degree correction hypothesis used the existing public continuous-roll adapter.
Measured roll was -44.6820047degrees, reached=true. Native total time9.43524s for
a requested3s trajectory; no new roll limits or camera transforms were introduced.

Fresh all-camera images show both distal fingers separated across the cap-facing
view. Their approximate face parallelism was accepted by the agent; this was not
operator confirmation or grasp readiness. Supporting depth line/plane estimate
was25.3285degrees and is not a calibrated angular accuracy claim. Actual tips
still needed translation to the cap. Post-correction image:
http://100.64.0.1:8090/analysis/labowner/face-detail-1792857830376669263.png

Face577 exposed an API receipt bug: cap_face_parallel_confirmed=true but stale
status needs_cap_face_alignment and hardware_motion=false remained, with the
pre-correction approach observation. Fixed the existing TopGrasp handoff to keep
the native motion fact, restore the pending state, and use newly measured views
and pointing after correction. Historical face577 receipt is preserved unchanged.

Approach578 used TopGrasp.approach_step, mandatory fresh face review, then25mm down
and15mm negative robot-x as a declared positioning hypothesis. Final measured
down-axis error7.1207degrees; native movement completed, status needs_contact_review.
Head detail shows cap still about11pixels right of gap centre; RealSense shows tips
above cap. No closure was attempted from578. Approach579 continues through the
same API with a reviewed20mm positive-x/20mm-down hypothesis.

Directive115: catalog search found TopGrasp and reviewed-move-capture-and-event.
Extended TopGrasp.close_with_evidence to import close_reviewed, capture_views /
capture_and_find_api and the existing exact-view event backend, preserving each
lower API. Timing/search arguments and review_event callback are caller inputs.
CLI close --review-event requests agent image review in the same process;
close-event-review resumes only the event stage, never another physical close.
No event is inferred from aperture alone. Capture failure preserves the closure
receipt; unknown event delivery is not automatically resubmitted.68 offline tests
passed. This new closure composition has **not** succeeded physically and has not
been submitted for promotion.

Other uncommitted work from this continuation: measure_scene delegates optional
height-plane hypotheses to hub.vision.ray_to_plane; original depth is retained.
test_height_point/test_relative_point_delta/test_close_reviewed_timing previously
passed10 checks. Height assumptions did not establish successful metric grasp
positioning. Do not treat plane566 or any historical run coordinates as defaults.

Approach579 subsequently completed the reviewed20mm positive-x/20mm-down motion,
with down-axis error7.4597degrees. Fresh three-camera images show the cap shifted
left in RealSense and the flask body rotated in head view during the open-hand
approach. Marked other_error at1792858399.780939. No closure/lift followed. Both
tips remain visible across the cap-facing plane but shallow at cap/neck height;
actual opposing-pad contact is not yet established. The hand remains open near
the table flask. The stage is empty. Latest snapshot:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792858366202423437.png
Source: approach579/approach-step/move/views/report.json.
