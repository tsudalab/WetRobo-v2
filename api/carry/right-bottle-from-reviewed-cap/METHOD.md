# right-bottle-from-reviewed-cap

**Status: in_use**

Existing reviewedPhase and right_capped_tube phases applied to the right-table fallen capped50mL tube, with current head/phone5 localization, rack-hole review, guarded cap lift, upright hypotheses and insertion attempts.

## Setup

Only arm1 leased/moved; no calibration; arm2 used only as stationary wrist-camera viewpoint; arm3/4 untouched. Current accepted phone5/head. Configuration contains per-run measurements, not reusable coordinates.

## Measured results

Supervised physical success: rack source site radius313 to252mm, upright tube4,0 moved to previously empty1,0, held width11.9-12.0mm, extraction43.05mm. Fresh post-release wrist/phone5 and final complete5x16 grid verified destination and empty source. First close empty; corrected second close held. Rack shifted/rotated, pre-existing lying deck tube displaced over edge (fallen1211-0131-1). Reverse route completed; visible folded zero pose residual0.0539rad, reached=false; lease released. Offline address-mapping test passed.

## Verdict

Successful supervised rack relocation and same-rack tube transfer, not autonomous replay certification. Bring an unreachable rack near first; remeasure after all rack movement. Semantic low-ray-gap picks still require actual part identity review.

## Earlier results and verdicts

- 2026-12-03 (labowner, results): FAILED rack placement. Several real lifts; rim releases toppled and rolled off rack. Final capped target lies on front-right clear tabletop. Microscope displaced during earlier motion and contacted in failed home attempts. Approach20 q6 requested2.56rad but stopped near1.34rad at5.21Nm; equivalent negative wrist approach21 reached−0.90rad. Correct23 changed tool direction despite flange correction. Blue rack measured deck52.7mm versus registered54.8mm; reused blue_rack, no recalibration. Arm1 pu
- 2026-12-03 (labowner, verdict): Not a proven rack-placement workflow. Use actual pad/tube direction and insertion-depth evidence; runtime unmounted-x reference differs from physical mounted-y finger motion. Native pose/wrist response requires diagnosis before another insertion trial.
- 2026-12-08 (labowner, results): 2026-12-03 run_microtube_20261203: grasp closure13.4mm, measured lift48.7mm, stationary held images44.7s apart in head+phone5. Initial return shifted rack; tube pivoted without aperture change. Broad righting recovery toppled nearby clear large tube. Seat tracker matched background with71.3mm ray separation. Re-selected actual tip, place_tip, visually reviewed release and40mm empty retreat returned microtube upright in free purple-rack hole. Native park folded but reached=false residual.0535rad,
- 2026-12-08 (labowner, verdict): Partial task: pickup/hold and eventual return verified, but leave-other-objects-alone requirement failed and exact zero unverified. Do not certify or replay as autonomous success. Measured current-pose translational placement succeeded after unreliable broad reorientation and template tracking.
- 2026-12-08 (labowner, setup): Evidence carry/right-bottle-from-reviewed-cap/run_right_table_20261202; existing reviewed_phase.js and right_capped_tube.py.
- 2026-12-08 (labowner, results): Arm1 2026-12-08 trial2: SAM3 cap ray gap 3.9 mm; approach residual 2.45 mm/0.53 deg; grip 33.2 mm holding_something true before and after lift; ee vertical rise 27.51 mm; hold 2.0019 s; return residual 1.92 mm. Release and 77 mm retreat visually left tube lying independently, surrounding objects unchanged. Home reached with 0.0141 rad worst residual. Park pending at recording time.
- 2026-12-08 (labowner, verdict): Body hold and same-place return physically verified with fresh fixed/wrist images. Not a righting, insertion or autonomous replay certification. Entry: right_capped_tube.py run(config,phase,output) paired with reviewed_phase.js reviewedPhase.
- 2026-12-08 (labowner, results): Task move_lying_tube_to_table_target stopped before pickup because requested uncapped 50 mL tube was not identified. Phone5 raw semantic marks returned zero; upright semantic measurement found the different blue-capped tube at forward 0.491 m left 0.274 m, head 0.480 m left 0.275 m. After arm1 fold phone5 found capped tube at 0.495 m, 0.274 m. Supplied 0.014 m centre height remains hypothesis. 29 tests and 4 subtests passed. No physical transfer through new function.
- 2026-12-08 (labowner, verdict): Software preparation and real scene measurement only; no grasp, retained carry, placement, or target-distance success. Need matching target setup/identity before physical comparison. Entry: carry/right-bottle-from-reviewed-cap/transfer_held_tube.py --table.
- 2026-12-08 (labowner, setup): carry/right-bottle-from-reviewed-cap/hold_tube_20261208_trial2
- 2026-12-09 (labowner, results): 2026-12-08 move_tube_20261208_codex: uncapped tube initial table(0.190,0.308)m; closure and lift32.8mm holding_something true; lift56.8mm. Carry283 aperture samples no change; lowering282 max0.002 ratio. Post-fold final(0.200,0.050)m,10mm from(0.210,0.050)m target. Arm2 unchanged, no collateral movement observed. Park reached=false residual0.0543rad but visually folded.
- 2026-12-09 (labowner, verdict): Reviewed physical carry/place succeeded. One run, not autonomous replay certification or local-model comparison.
- 2026-12-11 (labowner, results): 2026-12-09 right-table arm2 target beside purple rack recovered to tall blue rack near-end head-6 hole. Cap grip39.7mm,100mm lift; final insertion44.2mm,lean12.8deg. Final semantic cap table[.34527,.02275,.12010]m raygap1mm, top-down model reachable15deg. Rack shifted and target rolled during failed approaches before recovery. Bothpark reached=false residual~.055rad althoughvisiblyfolded. Evidence carry/right-bottle-from-reviewed-cap/stand_right_20261209, six offline tests pass.
- 2026-12-11 (labowner, verdict): Successful visually reviewed placement and measurement. Not autonomous replay or cap-turn validation. Reuse measure-plan composition and existing reviewedPhase wrapper; remeasure all scene coordinates.
- 2026-12-11 (labowner, setup): Fresh accepted head/phone5 calibrations, explicit14mm resting-centre-height hypothesis, measured held middle6.3mm stereo ray gap. Evidence carry/right-bottle-from-reviewed-cap/move_tube_20261208_codex.

Tried by labowner on 2026-12-03; last updated by labowner 2026-12-11.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/carry/right-bottle-from-reviewed-cap/purple2_transfer_20261211`; left behind: audit/after.png, audit/after_grid.jpg, audit/before.png, audit/before_grid.jpg, placement01/held_tip/eye.jpg, remeasure01/eye/eye.jpg, remeasure02/eye/eye.jpg, review01/head.png, review01/phone5.png, review02/head.png, review02/phone5.png, source01/eye/eye.jpg).

## Update notes (from the weekly refresh)

- 2026-12-03 (labowner): what (as this caller put it): Reuse reviewed_phase.js and right_capped_tube.py for arm1 microtube pick, hold, return; optional detailed_phase composes existing RGB detail renderer with existing phases.
- 2026-12-08 (labowner): what (as this caller put it): Existing reviewed tube phases used for top-down lying-body pickup, 30 mm commanded lift with measured two-second hold, and same-place return; semantic_body_measure composes tip-in-cameras and lift optionally records held-grip/dwell evidence.
- 2026-12-08 (labowner): what (as this caller put it): Extension: carry_held_lying_to_table in transfer_held_tube.py composes existing move/release phases with TableFrame/current observed attachment; measure_lying_objects composes upright SAM and existing table-ray/long-axis readers.
- 2026-12-08 (labowner): what (as this caller put it): carry_held_lying_to_table(config, output, review) preserves current orientation and measured attachment, carries to TableFrame target, lowers, opens and withdraws after image review. Existing right_capped_tube move/release APIs own motion; continueTransferReview composes interactive continuation and outcome snapshots.
- 2026-12-09 (labowner): what (as this caller put it): Existing reviewed tube phases with composed stereo landmark measurement, current-state yaw/seating preview, insertion review and semantic cap/reach handoff.
- 2026-12-11 (labowner): what (as this caller put it): Existing reviewed transfer unit extended with purple2 rack-first indexed microtube transfer composition; calls rack_holes, tip_by_eye, grip_cap, microtube_grid_transfer and native routes. Entry carry/right-bottle-from-reviewed-cap/purple2_transfer_20261211/run.py --config CONFIG --phase PHASE --output NEW_DIRECTORY.
