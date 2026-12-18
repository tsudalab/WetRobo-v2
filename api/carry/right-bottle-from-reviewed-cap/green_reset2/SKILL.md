# Green rack reset, second round

Physically verified on 2026-12-11: arm3 picked a lying open-lid 1.5 mL
microtube near its rim, turned it bottom-down in the same hand and released
it standing independently in the green rack. One tube; no handoff. Final
hole is row0,column12 (zero-based final arm3 grid), with a slight lean and
cap end up. Final identification and parking receipts are in `attempt01`.

## Entry

`python run.py --config CURRENT.json --phase PHASE --output NEW_DIRECTORY`

This adapter calls the existing `right_capped_tube`, imports the successful
purple run's `lying_grasp_goal` and offset phases, and the earlier green run's
measurement/placement phases. It does not copy their motion implementation.
Use the existing `reviewed_phase.js::reviewedPhase` and
`purple_reset_codex_0400/review_detail.js::reviewedDetail` to compose each
phase with published snapshots, optional enlarged view and preceding reviewed
unit result. The wrapper's `--dry-run` dispatches no motion.

## Fast start in a new place

1. Read runtime arm/camera facts and notes; lease only the authorized table.
   This task prohibited calibration: accepted front/side records were reused.
2. Capture current views, select the lying tube's rim and closed tip, and use
   `measure`. Supply `source_camera`, `picks` (normalized upright pixels and
   explicit height hypotheses), `jaw_height_m`, `arm`, `token`, and `run`.
   The imported near-rim fraction is 0.04; this is a trial hypothesis.
3. `grid` reads the named `rack` and `grid_cameras` with current hub rack-holes.
   Review labels; clear tubes may be marked open and a moved rack can reverse
   its column numbering. Never reuse today's coordinates or pixels.
4. Preview `approach`, execute, inspect both pads, `close`, inspect, then
   `lift`. This run measured a12.0mm grasp and roughly75mm flange rise.
5. `preview_yaws`, then execute `right` using the selected candidate's actual
   config file. Here60deg yaw yielded a retained bottom-down tube and5.86deg
   native orientation residual. The measured opening became9.3mm.
6. Remeasure any moved rack. Mark current tip/rim in two views with
   `reviewed_held`; use `place_from_tip` with `grid_report`, `held_report`,
   `destination_rc`, and `tip_above_deck_m`. This run's tip ray gap was3.9mm;
   it was not assumed to be exact. Observe the final approach.
7. Review individual final descents. This run requested15mm and achieved
   about5.6mm flange travel, without a native contact flag. Loosen to a
   reviewed aperture, then `release` and retreat.13.3mm loosen followed by
   27.4mm release and80mm retreat left the tube upright independently.
8. Park both leased arms, inspect the tube after parking, identify the final
   hole against a fresh reviewed grid, report units/outcome, and release.

## What depends on this bench

The side camera showed the lying tube; module was arm3's wrist view. Front
gave the clearest independent standing proof. Source endpoint heights6mm
and1mm and jaw height15mm were hypotheses, not calibrated tube dimensions.
The current robot supplied gripper geometry and true vertical. No timing
closure was used because the profile lacked timed-close load-variation facts.

The cable loop shifted/turned the green rack during righting and approach;
report_fallen1211-0438-2 and the collision event retain this evidence. Existing
upright tubes remained. No new tube fall was observed in this round.
This is a supervised success, not certified autonomous replay.

## Evidence

`attempt01/measure01/selected.png`: original lying tube selection.
`approach01`, `close01`, `lift01`, `right01`, `held01`, `place01`, `down01`,
`loosen01`, `release01`: measured phase receipts. `before_snapshot.json` and
`released_snapshot.json` retain camera-image paths. Native receipts report
tracking residuals; task success comes from post-release images.

Final fresh front/side grids both show row0,column12. The approach requested
row2,column12; rack movement and tip error mean it is not a precision-addressed
placement. Both arms are visibly folded at their zero stops; native parking
reported `reached=false` with residual0.0484rad (arm3),0.0559rad (arm4), close
to the starting folded residuals. Do not claim exact encoder zero. The local
Git index is read-only, so this run could not commit the two new code/doc files.
