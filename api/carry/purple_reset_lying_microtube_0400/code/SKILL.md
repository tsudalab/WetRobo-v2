# Purple rack: lying microtube to upright

Supervised physical success on 2026-12-11: one initially lying, open-lid 1.5 mL
microtube stands bottom down in the purple rack, row 2 column 6 (zero-based,
arm1 numbering). This is not an autonomous replay certification.

## Entry and reuse

`run.py --config INPUT.json --phase PHASE --output NEW_DIRECTORY` composes the
hub's `right_capped_tube`, `tip_in_cameras`, and `rack_holes` APIs. The tool-host
`reviewedDetail(tools, reviewedPhase, args)` in `review_detail.js` calls the
existing `reviewed_phase.js` and optionally a fresh enlarged `look` view. Use
that composition for both measurement and motion phases. No joint commands or
new refusal checks are added. Each phase writes its measurement/native receipt.

Read current robot facts, own the arm lease, and follow the current task's
calibration instruction. This run explicitly prohibited calibration.

## Fast start in a new place

1. Read notes and current calibration status; capture before images. Measure the
   rack with `rack_holes.grid`, and review its labels and physical row count.
2. On a current calibrated view, identify the lying tube's rim and pointed end.
   `measure` uses explicit height hypotheses on the table plane. Do not reuse
   this run's pixels, Cartesian targets, joint poses, or lease token.
3. Approach with closing direction across the tube, gripping near the rim.
   Review opposing pads, close, then lift and verify attachment. In this run
   closure stopped at 9.6 mm; the requested 80 mm lift produced about 75 mm.
4. `preview_yaws` evaluates the existing public righting API. Run a reviewed
   candidate and inspect the tube itself. A single arm changed the lying body
   direction to approximately vertical; no handoff was needed. Measured native
   orientation error was 8.65 degrees on the successful attempt.
5. Localize the bottom and hole afresh. The local model failed to identify the
   transparent bottom across both cameras (41.8 mm ray gap). A hand-picked pair
   also disagreed by 13.4 mm. Neither was treated as precise triangulation.
   `seat_plane` therefore used an explicitly labelled height hypothesis and
   the clear phone5 view, followed by image-reviewed corrections.
6. Lift before lateral corrections. `offset` with `transit_lift_m` calls the
   existing full-rotation path API for lift/translate/descend. The successful
   attempt needed an inward correction equivalent to two measured rack rows.
   Final descents were reviewed individually. One 15 mm descent achieved only
   about 7 mm and changed joint-5 load from about -0.9 to -0.04 Nm.
7. Loosen, then release and retreat. Verify the tube remains bottom down in a
   hole after the hand is clear. This run loosened to a measured 12.7 mm before
   opening to 26.4 mm. A preceding attempt fell at release and was recovered.
8. Identify the actual hole, park, and release leases. The final grid missed
   the rear row and returned 4x16; visual correspondence with the earlier full
   5x16 grid required a reviewed +1 row offset. It identified row 2 column 6,
   not the nominal approach target row 2 column 9.

The whole exploratory session took about 38 minutes including a failed attempt;
the successful second pickup through release took about 11 minutes. This is an
observed development duration, not a fast replay claim.

## What depends on this bench

Phone5 showed the tiny transparent tube more clearly than head. Module3 showed
near-rim grip and independent release. The rack deck plane came from the hub's
registered rack facts; source endpoint heights were hypotheses. Far-reach
motion and jaw geometry had millimetre-scale residuals. Runtime `park()` folded
the arm but reported `reached=false` with 0.0532 rad residual and preserved wrist
roll; do not describe that as exact encoder zero. Arm2 remained at its initial
native folded pose. No left-table arm was leased or moved.

## Evidence

`attempt02/close01`, `lift01`, `right01`, `release01`, `park01`, and `identify02`
hold the relevant receipts. `attempt02/identify02/verified.png` shows the
independently standing tube and hole label. The first-attempt fall was recorded
as `1211-0356-1`. This workflow still needs visual judgment and corrections;
do not replay this attempt's saved configuration as a new task.
