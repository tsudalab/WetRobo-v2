# left-table-capped-tube-righting

**Status: in_use**

Extend existing cap-righting procedure with arm-specific shared triangulation and public Cartesian phase runner; trial on two fallen 50 mL tubes.

## Setup

Entry carry/right-bottle-from-reviewed-cap/green_reset8/run.py --config CURRENT.json --phase held_grid --output NEW_DIR; lower public phases and reviewed_phase.js handle execution. Saved trial JSONs are evidence, not defaults.

## Measured results

green_reset8: one cap-up microtube independently standing in green(2,8) after arm3 park02. Final grip12.5mm; measured insertion22.1mm; full opening69.2mm; straight rises58.4+58.1mm. Post-fold full5x16 grid pitch12.9mm RMS0.6mm; front/side verified. Earlier failed releases and green rack displacement are recorded. No calibration; arm3 only. Offline composition tests2 passed.

## Verdict

Supervised physical reset succeeded, not an autonomous or speed-certified replay. Actual held-tip correspondence and cable clearance after release determined success; do not replay saved poses.

## Earlier results and verdicts

- 2026-12-02 (labowner, results): Current front/side triangulation for arm4: red-rack cap [0.040225,-0.285369,0.857074] m, paired ray residual 0.758 mm; cap to conical tip separation about 108.6 mm. Top-grasp path dry-run valid. First Arm.go_home failed before dispatch with EROFS at hub/state/motion/arm4-1796191539.353. No grasp attempted. Arm state unchanged from folded handover.
- 2026-12-02 (labowner, verdict): No physical task success. Shell has workspace-only writes but Arm._stream hardcodes required logs to hub state/motion. No general motion MCP tool available. Resume requires supported motion execution/log access; do not change guards or calibrations. Draft runner kept with trial data, not promoted as working capability.
- 2026-12-02 (labowner, results): Real arm4 cap grasp and 60mm lift verified in front/side; jaw width40mm. Righting/carry phase through reviewedPhase succeeded, tube now held cap-up with tilt. Rack placement pending.
- 2026-12-02 (labowner, verdict): Use the combined reviewedPhase entry for each motion; it invokes both snapshots itself and returns before/after images and motion report. MCP required because shell cannot publish state/analysis.
- 2026-12-02 (labowner, results): Arm4 placed first tube upright in blue rack. Arm3 and arm4 recovered second tube but two insufficiently seated releases caused falls. Later oblique approach displaced rack. New clear-table plan could not continue because tube2 was outside usable views after rack contact. Geometry tests: 4 pass.
- 2026-12-02 (labowner, verdict): Reusable measured phase composition and first-tube success only; no successful two-tube task or tabletop fallback. Cap aperture about39.6–40mm arm4 and38.7mm arm3;33.5mm after body slip. Stable aperture does not prove no pivot. Preserve unknowns: hole sizing and cable snag cause not independently established.
- 2026-12-08 (labowner, results): Evening run_seat_search_20261202: checked all 12 cameras; missing tube remains unlocated. Four closures empty at ratio0.001. Fifth closure ratio0.191 straightened existing racked tube; opening and requested90mm upward retreat left it standing cap-up. Rack shifted during approach. No payload lift or full insertion depth verified. Five unit tests pass.
- 2026-12-08 (labowner, verdict): Partial physical straightening only. Front single-view cap depth varied by centimetres and did not establish finger-cap depth alignment. Side view excluded cap. Do not claim all tubes recovered or fully seated.
- 2026-12-11 (labowner, results): 2026-12-08 second harder return failed. Initial cap grip39.1mm,82.8mm extraction; recoverycap38.3mm. Native rim/contact stops,bodypivot and cap-to-body slip prevented uprightseating. Rackshifted and15mLleans. Cleanup drop left50mLontable. Finalcapstereo gap1mm,delta forward+135.6,left-122.1,up-103.1mm. Arm4visiblyfolded butpark reached=false0.0563rad residual;arm3untouched. Evidence carry/right-bottle-from-reviewed-cap/transfer_back_20261208_codex/RESULT.json.
- 2026-12-11 (labowner, verdict): Failed rack return and bench reset. Reuse successful cap approach with all three reach points; do not treat offsets,unchanged aperture or rim contact as proven insertion.
- 2026-12-11 (labowner, setup): Current cameras front/side; arm4 public lease and native guards. Existing code only; experimental placement_offset_m did not produce a successful insertion.
- 2026-12-12 (labowner, results): green_reset5 on2026-12-11: one single tube independently upright in green(0,3) after park.12.3mm held opening; ~77mm first lift;120deg yaw hypothesis; actual-tip ray gap0.2mm; release69.3mm, rise60mm. Initial overlapping-tube attempt failed and left tubes on rack. Green/yellow racks shifted, suspected cable contact. Park visually folded, native reached=false error0.0494rad.
- 2026-12-12 (labowner, verdict): Successful supervised reset of one tube, not autonomous replay. Verify physical landmark identity and insertion with wrist plus fixed camera; small stereo residual alone was misleading in failed first attempt.
- 2026-12-12 (labowner, setup): Entry carry/right-bottle-from-reviewed-cap/green_reset5/run.py --config CURRENT --phase PHASE --output NEW; calls existing workspace green_reset2 composition and current hub lower APIs.

Tried by labowner on 2026-12-02; last updated by labowner 2026-12-12.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/carry/right-bottle-from-reviewed-cap/green_reset8`; left behind: identify_final01/identified.png, tube1/measure01/selected.png, tube2/measure01/selected.png, tube3/measure01/selected.png, tube4/aim01/phase/eye/look0/eye.jpg, tube4/aim01/phase/eye/look1/eye.jpg, tube4/aim01/phase/eye/look2/eye.jpg, tube4/eye03/ends/end0/eye.jpg, tube4/eye03/ends/end1/eye.jpg, tube4/measure01/selected.png, tube4/measure02/selected.png, tube5/measure01/selected.png, tube5/overlay01/phase/front-overlay.png, tube5/overlay01/phase/side-overlay.png, tube5/predict01/front.png, tube5/predict01/side.png, tube6/measure01/selected.png, tube7/front_tip/measure01/selected.png, tube7/measure01/selected.png, tube7/predict01/front.png).

## Update notes (from the weekly refresh)

- 2026-12-02 (labowner): what (as this caller put it): Extend right-bottle-from-reviewed-cap with right_capped_tube.py and reviewed_phase.js::reviewedPhase(tools,args), composing MCP snapshot_all -> existing Python phase -> MCP snapshot_all in one call.
- 2026-12-02 (labowner): what (as this caller put it): Extend right-bottle-from-reviewed-cap with current-state tube measurement, cap approach, lift/righting, tip placement, and MCP snapshot composition.
- 2026-12-02 (labowner): what (as this caller put it): Reuse right_capped_tube and reviewedPhase for all-camera search and in-place straightening of leaning tube; optional surface-depth measurement calls hub vision.
- 2026-12-08 (labowner): what (as this caller put it): Arm4-only from-above cap grasp, extraction and original-hole reinsertion using grip-cap-from-above,tip-in-cameras,rack-holes and transfer_held_tube.
- 2026-12-11 (labowner): what (as this caller put it): Reuse green_reset2 reviewed phases to pick an isolated lying microtube near its rim, right it bottom-down, measure the actual tip, insert into current green rack geometry, release fully, rise60mm and verify after arm3 parks. green_reset5/run.py adds insertion-review and final-address compositions using existing APIs.
- 2026-12-12 (labowner): what (as this caller put it): Use the existing reviewedPhase runner and current hub right_capped_tube primitives for reviewed body grasp, same-hand righting, actual-tip localization, insertion, full opening, vertical cable clearance and post-fold verification. green_reset8/run.py adds held_grid by calling existing measurement and grid phases.
