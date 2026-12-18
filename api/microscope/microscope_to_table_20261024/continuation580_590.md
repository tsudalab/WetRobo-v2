# Operator photograph and body-grasp correction, 2026-10-25

The operator's supplied photograph matches
`face586/current_pose-cap-face-1792859078873215899/before_detail.png`.
The operator accepts that orientation and states that a body fitting between
the fingers should be grasped preferentially. Subsequent numerical cap-plane
optimization and the pointing change in face587 were unnecessary.

Pending face587 review was completed truthfully as unconfirmed, with hidden
finger landmarks null and no further correction. Its receipt remains
`face_correction_interrupted`; no grasp is claimed.

Existing `reach_reference` restored the measured face586 reference under the
own lease in restore588. Current fixture patches were matched before movement.
Final flange was [0.3758, 0.0184, 0.8112] m, requested axis error 0.8 degrees,
gripper ratio 0.9914. These are run evidence, not reusable coordinates.
Elapsed time was 45.692 seconds, not a ten-second transfer. Both side detail
images show the finger orientation restored, but the flask rotated on the table
between pre/post images. Exact contact location is unknown. An other_error
event was recorded at 1792860136.089923. No closure or lift occurred.

body589 reacquired the object. Manual broad-face centre correspondence in head
and side gave ray residual 27.143 mm and usable_candidate=false. That coordinate
was not executed; transparent outline/correspondence remains uncertain. Do not
call it a measured valid grasp position or rewrite camera calibration from it.

Existing TopGrasp now selects body in auto mode when current reviewed
body_fits_opening is true; explicit cap remains available for cap-specific tasks.
Body-specific image/contact keys and selected-part persistence reuse existing
alignment and closure APIs. The approximate accepted orientation must be
preserved rather than optimized solely for an inferred numeric angle.

The capture/event repetition notice was handled by extending the existing
move_capture_and_mark_event flow with capture_only, exposed as
capture_views.capture_and_mark_event. Capture/search imports existing APIs;
event review imports the existing mark_event backend and durable delivery state.
CLI --review-event waits for an agent's actual image judgment; --resume-event
records only that review. Tests cover alternate arm, exact-view binding, no
motion, capture failure, search order, null event, and uncertain delivery without
duplicate events. No promotion requested: successful transfer through the new
composition is still unproven.

Validation: 88 tests for grasp and capture/search/event contracts passed, plus
19 existing lower event/triangulation tests. body590 exercised the new CLI with
real current camera/state capture and an actual three-view review. The review
selected kind=null because no new event occurred after the already-recorded
restore588 displacement. This validates the no-event branch, not physical body
grasp, event video delivery, or a ten-second transfer.
