# level_jaw_two_view_stage_approach

**Status: interrupted**

Existing prepare_approach extended to import capture_and_triangulate using accepted side/RealSense RGB rays; existing level-closing native path and measured trace retained.

## Measured results

Resumed user authorization superseded retreat-only. no_head17 free rise residual 0.58 mm, maximum model tilt 0.385 deg. no_head20 and no_head27 each closed empty at ratio 0.00143. Level-closing near-stage lowering21/22 had residual20.43/21.93mm with no load fault. Full-rotation free lowering24 reached0.74mm/0.40deg, but approach25 had7.79mm/3.21deg. no_head29 suspected microscope displacement despite no rising-load fault; no_head30 empty retreat completed residual1.85mm and image verified flask remains stage. Downward alternative previews31/32 invalid at37.61/26.36deg axis error, no motion.

## Verdict

No grasp/removal success. Actual pad-height and fixture clearance remain unresolved. Do not repeat this side approach or reuse pre-contact fixture coordinates. Successful free-space motion is not grasp qualification.

## Earlier results and verdicts

- 2026-10-28 (labowner, results): 80mm standoff trial06: measured model jaw tilt final0.681deg, initial12.623deg alignment transient. 25mm pregrasp07: residual10.03mm, tilt max2.235/final0.338deg, contact_load warning joint4 trigger0.518Nm peak0.786Nm despite outer needs_image_review. No closure. Camera lighting expired during final capture, restored through light_on. Recovery08 opposite measured axis80mm plus true-up15mm: residual1.394mm, tilt max0.613/final0.455deg, fresh images empty hand clear and flask still on stage.
- 2026-10-28 (labowner, verdict): No verified grasp/removal. Do not interpret two-ray agreement or native completion as contact clearance. Head/calibration/tool correspondence still unresolved; further approach needs external evidence. API CLI now retains load fault and native trace; offline warning regression passes.
- 2026-10-28 (labowner, results): 2026-10-28 no_head09 empty withdrawal achieved final modeled tilt0.429deg. no_head11 coarse60mm standoff had actual target residual19.97mm, max tilt3.229deg. no_head13 relative observed fingertip-to-cap hover(+25mm runtime up) used target ray residual5.34mm and ambiguous tip residual17.96mm as correction hypotheses. Native approach warning: peak rises joint3 1.960Nm,joint4 1.299Nm,joint1 1.034Nm; target residual29.10mm; max tilt4.573deg. Images show microscope displaced. Collision marked and pub
- 2026-10-28 (labowner, verdict): Failed near-fixture relative correction. Do not promote or repeat this approach. Finger correspondence and clearance remain unresolved; controller completion does not establish safe endpoint.
- 2026-10-28 (labowner, results): no_head13 relative hover displaced microscope, peak approach-load rises1.96Nm(joint3),1.30Nm(joint4),1.03Nm(joint1), residual29.10mm; stopped, no closure. After user authorized RETREAT ONLY, no_head15 used measured current pose and inverse previous translation[-.0820754,.0287824,-.0561581]m. Native residual1.891mm, modeled tilt max4.776deg/final0.175deg. Fresh three-view snapshot1793145467052957160 stationary, open empty fingers withdrawn to stage front, small pink-cap flask remains supported. L
- 2026-10-28 (labowner, verdict): Retreat completed; original removal and full microscopy cycle remain incomplete. Do not retry failed relative-landmark approach or promote it.

Tried by labowner on 2026-10-28; last updated by labowner 2026-10-28.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/microscope-imaging-cycle`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/microscope/microscope_level_route_commissioning/code/`.

## Update notes (from the weekly refresh)

- 2026-10-28 (labowner): what (as this caller put it): Existing prepare_approach composes accepted side/RealSense RGB-ray coarse hover; existing capture_plan_and_approach relative-landmark branch now forwards native level_closing options. No head depth or refused transform used.
- 2026-10-28 (labowner): what (as this caller put it): Accepted side/RealSense RGB coarse approach plus relative fingertip correction through existing level-closing path. Head depth excluded. User-authorized empty retreat after collision now completed.
- 2026-10-28 (labowner): what (as this caller put it): Authorized flask removal without head depth, using current RGB, composed public capture/motion, guarded closures and retreat.
- 2026-11-07 (review, from a session): (level_jaw_two_view_stage_approach) tried: An initial hover peaked at 0.72° encoder/model tilt and finished at 0.17°. Later cap-hover31 peaked at 0.445°, but descent32 peaked at 0.582° and visibly displaced/tilted the flask without a load fault. Withdraw33 commanded a 50 mm upward recovery with the hand open, with maximum/final tilt 0.175°/0.036°; images showed no grasp. Useful for testing level-jaw travel; these trials did not qualify cap insertion, grasping or microscope placement. Use instead: Resolve opposing-pad geometry from improved observations before another final descent..
