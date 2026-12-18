# Actual state and evidence, 2026-10-27

Goal remains microscope-to-table and table-to-microscope in ten seconds each.
The operator permits promotion of successful components before that target.
No qualifying full timed cycle was completed in818–829.

818 reused native stationary open/close/open plus imported finger comparison.
Opening returned to0.9914; endpoint joint change was0. Earlier817 point selections
included pixels outside the moving pads; their depth-derived plan was not run.
Head calibration physical checks failed in this continuation (21.96 then11.21deg),
so all metric translations used registered side camera (0.84–0.86deg checks).

819 measured side visible pad271mm, cap196mm, body-depth192mm and neighboring
stage177mm above wood. Body-depth is not independent transparent-object geometry.
820 used a current relative pad/body hypothesis and reached a hover,8.29s motion
through capture.821 first had a caller JSON error (path instead of array), no
motion;821b corrected the input, inserted, and rotated the body on the stage.
That displacement was marked and the current body position re-reviewed.

822 closed on the body at56.4mm opening and lifted the entire flask clear of the
stage in side/RealSense images. Close plus lift/capture took10.182s.823 carried
with full rotation until joint6 stopped at-0.92728rad,6.0497Nm. No opening followed;
the complete flask was retained. The stop was marked.824 used current-axis,
fixed-wrist native motion and reached clear wood with the same opening.

825 and827 native support searches returned load_event_unclassified, with only
about2.5mm and1.66mm measured descent respectively. The latter used native
motion-gain baseline. No threshold or controller was changed.826 release review
was negative and no opening occurred.828 fresh review judged the low body edge
against wood with explicit transparent-depth uncertainty; partial release opened
56.4→61.2mm.829 empty upward30mm retreat left the same body on the tabletop.
This verifies independent support and the partial-release composition.

Current arm after829 is empty, opening0.8757, above the tabletop flask. Flange
[.1878,-.0349,.7419] is an observation only, never a replay target. The live
TopGrasp process waits for next829.json. Return the flask using current imagery
and the existing composed APIs; do not replay the interrupted823 route.

Useful corrections: CLI waypoint files are parsed by CLI; TopGrasp options
require the array itself. measure_scene's pixel field is normalized0–1. Small
partial opening left the body stable in this one run; repeated regrasp success
and total-cycle speed remain unproven. The new support-reference orientation
experiment remains separate and unpromoted.
