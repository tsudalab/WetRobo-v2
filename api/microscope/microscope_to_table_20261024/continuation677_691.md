# Body grasp, stage carry and independent release, 2026-10-25

Existing TopGrasp search/action/continuation and reviewed_vertical_move were
extended by imports, not new motion controllers. Runtime up, pose, opening and
camera observations supply geometry. Current route inputs remain attempt data.
Searches for the grasp/search and grasp/vertical-move compositions returned no
additional composition. Existing TopGrasp was retained. The optional catalog
stage can now be omitted when the next lower API is already selected.

## Physical evidence

- 677: pointing correction reached 2.18 mm position residual / 0.9 degrees axis
  residual but the legacy 2 mm criterion reported interruption. No grasp claimed.
- 678–681: invalid target correspondence: microscope base label at side318,328
  was mistaken for flask body. Actual body was near side340,334 below pink cap.
  Wrong-target event1792872213.1639519 invalidates these face/target selections.
- 682: corrected actual-body relative approach, 13.343 s including images.
  Absolute ray fit was rejected; existing relative branch remained a hypothesis.
- 683: TopGrasp approach_step imported native reviewed_vertical_move, retained
  the measured full orientation and handed its actual new views to contact
  review. Body close took3.252 s, aperture0.8071 / reported width56.4 mm.
- 684: TopGrasp close-event-review -> internal search -> imported
  reviewed_vertical_move ran inside one durable sequence:
  body683_approach/grasp-search-1792872591853208268.json. All three cameras show
  whole clear body and pink cap lifting together. Flange rise35.9 mm,
  residual4.084 mm, native motion6.554 s. Attachment verified visually.
- 685: proposed200 mm first rise failed native IK range; no motion dispatched.
- 686/687: current measured stage was188.3–188.75 mm above table. Body centre
  height50 mm remained an explicit hypothesis. A185 mm first rise followed by
  measured target +25 mm offset passed native planning. Carry687 retained the
  whole flask, residual1.165 mm, native8.205 s, full API12.462 s.
- 688: public contact search descended17.250 mm, lateral2.188 mm, and returned
  load_event_unclassified. It is not a force-based support certificate.
- 689: fresh three-camera images and original-pixel details judged lower body
  edge at stage and footprint within support. Transparent/pad occlusion retained.
- 690: existing visual-contact release adapter opened to0.99. Whole flask
  remained on stage. Its native placement_confirmed:false remains unchanged.
- 691: empty40 mm upward withdrawal left the whole flask on the stage in all
  three views. This independently verifies placement after opening.
  Snapshot: http://100.64.0.1:8090/analysis/labowner/snapshot-1792873244112933268.png

This is a supervised completed table-to-stage transfer, not a ten-second leg.
Inspection time and separate approaches cannot be excluded from that goal.
Current next step: regrasp stage-supported body through integrated TopGrasp,
retaining successful orientation, then lower it to the table and time the whole
operation. No stored pose from this attempt is a default for the next object.

## Verification and scope

174 arm-free tests passed for the measurement, runtime vertical path, raw-image
detail and grasp/search handoffs. After allowing direct continuation without
catalog search,83 focused grasp tests passed. The exact new no-search branch
still needs physical use before a promotion claim;684 used the search branch.
The original full ten-second down/up objective remains active.

## Direct continuation validation694/695

Attempt692 reached the body-side approach but closure was never dispatched:
contact imagery expired while face review was being supplied. Its interrupted
receipt remains, with null continuation. No stale evidence was re-dated.
Attempt694 refreshed the actual images, retained approximate face alignment and
used one command for current-pose review -> close/capture/event -> imported
reviewed_vertical_move, with no intervening catalog call. Body closure took
2.706 s at aperture0.7943;695 lifted the whole flask clear of stage in all three
views. Flange rise40.66 mm; native lift6.067 s, full lift API8.336 s.

Combined result: body694_stage_close/grasp-search-1792873600390198624.json;
closure/lift child: grasp-search-1792873635910639041.json in the same directory.
Verified image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792873713234037461.png
This validates the new direct handoff physically. It does not claim the ongoing
stage-to-table transfer is complete or ten-second speed has been reached.

## Return to table696–700

Fresh catalog search returned reviewed_vertical_move for a measured horizontal
translation followed by descent. Extend its existing waypoint derivation with
`measurement_translate_first=True` / `--measurement-translate-first`; project
the current measured delta onto runtime up, then use its horizontal component
as the first waypoint. Optional measurement_lift_m raises that horizontal leg.
No waypoint, pixel, pose or angle is a new default. Native plan_path/move_path
still owns IK/execution.16 focused route tests passed, including a non-z up axis.

696 native preview passed.697 carried the whole flask horizontally clear of
stage, then down to a measured table-relative hover in one native route.
Native residual2.690 mm, rotation residual0.354 degrees, native8.282 s / complete
API12.664 s. Source body height240 mm was an explicit geometric hypothesis;
table goal was freshly measured, not a stored robot coordinate.698 native contact
descent measured40.162 mm and returned load_event_unclassified.699 released
after actual multiview support review.700 withdrew the empty hand50 mm; the
whole flask remained on table in all views, independently confirming placement:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792873989651727933.png

Existing profile_turn_latency.py recorded697 call8.293 s: native baseline1.075 s,
holding/refresh/ramp1.122 s, trajectory pre_step+step2.501 s, endpoint convergence
2.181 s, outside native log1.395 s. No setup/settling was relabelled as trajectory,
and no controller gains or fixed guards were changed. Thus reducing the requested
trajectory duration alone cannot establish a ten-second whole leg. Further work
must reduce repeated setup and review overhead through public compositions.

Current state: flask independently supported on table, gripper open and50 mm
above release; no pending dispatch. Goal remains active. Direct grasp/lift change
was requested for promotion as20261025-labowner-5bf703 after694/695 succeeded; this
later horizontal-first extension is a separate physically verified update.
