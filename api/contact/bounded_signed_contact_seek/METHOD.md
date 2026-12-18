# bounded_signed_contact_seek

**Status: in_use**

Public Arm.plan_contact_descent / Arm.descend_until_contact prototype: bounded vertical descent with signed sustained joint-load stop, real tool sweep, native torque/tracking/workspace/lease/stop cleanup, post-hold readback; never certifies physical table contact.

## Setup

Run17 installation07; own arm1 lease, registered side camera, q6 fixed, native torque/tracking/workspace/lease guards intact. Frame-bound exact self-depth review used only for extra articulated hover audit after passing hub path.

## Measured results

One supervised flask grasp and lift succeeded visually. Closing-axis tilt12.852→3.837deg, jaw reposition5.142mm; new descents36.171+17.088mm with no load event. One-second close left26.8mm opening; no measured joint motion during closure and modeled fingertip rise0.888mm. Jaw lift38.113mm, lateral2.353mm, gripperratio.3771 stable; fresh side image shows flask carried above bench. Returned37.147mm, reviewed supported image, opened1.005s, retreated empty. 34 tests+21subtests passed. Earlier Run17 signed-load stops remain unclassified; earlier empty closes raised lowest finger~7mm.

## Verdict

Observed one supervised grasp/lift/return, not certified zero-start replay. Critical fix: reduce closing-axis tilt and include aperture-dependent finger height, preserving successful anchored approach. Table touchdown remains unproven by torque/geometry alone; no calibrated fingerpressure. Evidence grasp/flask-level-grasp/SKILL.md and run17_contact_reference.

## Earlier results and verdicts

- 2026-10-12 (labowner, results): 2026-10-12: free-space 10 mm request reached 7.667 mm, no load event; 38 mm approach reached 34.132 mm, no event. Final bounded18 mm request stopped after11.635 mm on J3 signed unloading+0.483 Nm sustained~124 ms (threshold0.46 Nm); native measured hold and holding gains completed. Earlier approach J3 peak+0.435 Nm. At unchanged stopped joints later residual only+0.055 Nm: gain/friction/motion transient remains plausible. Model lowestfinger5.24mm with calibration uncertainty12.1mm; images do not
- 2026-10-12 (labowner, verdict): Load-event stop mechanism physically exercised; light tabletop-contact detection not validated. No automatic continuation or closing after event. Need matched free-motion/gain baseline or calibrated force/contact evidence before claiming support contact; do not tune threshold merely to obtain a trigger.
- 2026-10-12 (labowner, setup): Firstbench arm1 stock Piper five driven joints; runtime registered side calibration/up/tool geometry; no force sensor calibration; own lease. Source contact/contact_seek; physical evidence see/molmo_er_grasp/run16_contact_seek. Fixed guards preserved. Operator-permitted table/target contact; explicit reviewed cap-depth pixels retained in audit.
- 2026-10-12 (labowner, results): Free 18mm trial descended16.071mm, no signed-load stop; subsequent40mm trial descended35.710mm, signed load event but posthold pose drift4.34mrad prevents contact identity. Final10mm request descended2.671mm flange and1.696mm lowest fingertip, stopped unclassified. Two one-second closures empty. Lowest tip rose7.191/7.452mm during closing: arm drift~3mm plus aperture geometry~4mm. Free-hover control had zero measured joint drift but aperture-only lowest tip rise6.162mm. 32 tests +18subtests pass
- 2026-10-12 (labowner, verdict): Table touch and flask grasp remain unverified. Open-finger floor clearance is insufficient: plan full closure geometry and reobserve displaced target. Load relaxation and stall cannot independently identify support contact. Fixed-q6 leveled-hover alternatives are being checked, not yet executed.
- 2026-10-12 (labowner, setup): Run17: own arm1 lease; registered side camera; fixed q6; installed source installation07. Existing torque/tracking/workspace/lease guards unchanged. Motion-gain baseline is explicit opt-in for verified free hover only.

Tried by labowner on 2026-10-12; last updated by operator 2026-10-13.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/contact_seek`).

## Update notes (from the weekly refresh)

- 2026-10-12 (labowner): what (as this caller put it): Bounded native guarded descent with frozen signed-load reference, post-hold observation, and aperture-dependent fingertip-height prediction.
- 2026-10-12 (labowner): what (as this caller put it): Native guarded bounded descent with frozen signed-load detection, posthold classification and runtime aperture-dependent fingertip-height prediction; tested in leveled flask grasp.
- 2026-10-12 (review, from a session): tried: Clear-space descent traveled 16.071 mm with no load event despite a +0.401625 Nm joint-3 moving residual. A support trial stopped after 35.710 mm at +0.474863 Nm active-reference change, then relaxed to +0.07915 Nm and remained unclassified. A further trial descended 2.671 mm at the flange but only 1.696 mm at the lowest fingertip; table contact was still unconfirmed. Useful for bounded load-triggered stopping; these trials did not validate it as a table-contact detector. Use instead: For contact classification, investigate a separately trained and frozen matched free-space residual mod
- 2026-10-13 (review, from a session): in_use: Executed free-space trials descended 7.667/10 mm and 16.071/18 mm without load events or native faults; cleanup completed. A support-seeking trial stopped after 35.710 mm at a +0.474863 Nm active-reference change, but its relaxed residual was +0.07915 Nm and contact remained unclassified. A later combined grasp sequence achieved one supervised lift of 38.113 mm, without establishing contact-detector sensitivity. Use as a bounded load-change stopping method with explicit unclassified outcomes. Table-contact detection, autonomous repeatability, placement and holding endurance remain unve
- 2026-10-13 (review, from a session): tried: A clear-space trial descended 16.071 mm of 18 mm requested without a load event or native fault, despite a +0.401625 Nm J3 residual. A support trial stopped after 35.710 mm at +0.474863 Nm, then relaxed to +0.07915 Nm after hold and remained load_event_unclassified. Table contact was not verified. Use for guarded bounded descent and collecting contact candidates; current trials do not validate light table-contact detection. Use instead: Use matched free-space motion controls and independent fingertip/support evidence before classifying a candidate as support contact..
- 2026-10-13 (review (folded duplicate record)): (Bounded contact descent) [in_use] Run bounded signed-load descent with guarded stopping, native hold cleanup and explicit contact-candidate classification; use the accompanying README for installation and measured limitations.
- 2026-10-13 (review (folded duplicate record)): (Bounded signed contact descent) [in_use] Run guarded bounded descent with signed load-change stopping and post-hold classification when investigating possible support contact.
