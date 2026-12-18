# Green reset8 — arm3 microtube reset

This is a supervised reset record, not an autonomous replay recipe. Final
standing status must be read from the outcome record and post-park images.
No calibration, arm changes, controller changes, or new refusal checks were made.

## Entry and reuse

`python run.py --config CURRENT.json --phase PHASE --output NEW_DIRECTORY`

`--dry-run` previews the existing public motion phases. `held_grid` calls
green_reset6's reviewed stereo measurement and rack grid phases and returns
both report paths. All motion remains in the current hub right_capped_tube
adapter. Use the parent reviewed_phase.js to execute and publish the snapshot.
Inputs are current measurements or explicitly labelled hypotheses; do not replay
the saved poses, tokens, pixels or rack addresses as a new reset.

## What worked in this run

Tube7 was selected on the table left of the green rack. Its actual mouth was
separate from the hinged lid. A near-rim body grasp stopped at12.3mm and a
100mm requested lift achieved approximately96.8mm. The first closure was empty;
the approach had stopped19.36mm short and subsequent20mm commanded lowering
achieved about12mm. The successful grip followed that lower approach.

After righting, the pointed bottom was directly visible in front. After the
first placement translation it became visible beneath the finger in side too.
The two reviewed tip selections gave0.5mm ray gap. This is measurement agreement,
not proof that arbitrary selected landmarks are the same physical point.

The final insertion approach used that current tip measurement and the earlier
complete grid from an unchanged rack. Wrist and front images were reviewed before
full opening. The release opened to69.3mm and rose approximately58mm for the
requested60mm straight retreat, before parking.

## Failure evidence and portability

Several earlier pickups closed empty or shifted their targets. Tube2 was dropped
beside the rack during an unsuccessful placement. Tube5 was held but its initial
tip selection confused the hinged lid with the body; later corrected righting
plans had large orientation error. It was returned to the table beside green,
where it rested mouth-down. Do not treat an inverted tube's tip as a table-plane
point: that produced an implausible72.5mm apparent length here.

The wrist cable shifted the rack during earlier turns and crossed its top during
release. A partial grid under arm occlusion may number only the visible columns;
this run returned both16-column and12-column extents. Re-observe the whole rack
after the arm folds and identify the actual occupied hole then.

Native upright plans may report a valid position while carrying substantial
orientation error. Tube7 righting reported22.29deg residual. Review the actual
body direction; a valid plan alone does not establish upright insertion.

## Fast start in a new place

Read current runtime facts and the applicable source skill; verify accepted
calibration read-only when recalibration is prohibited. Inspect the rack top and
one isolated tube. Use current mouth and closed-tip selections, execute the
existing grasp/lift phases, and review attachment in wrist plus fixed images.
Measure the actual held tip after turning. Approach an interior hole, verify the
bottom below the deck, fully open, rise60mm, fold, and inspect again. The extensive
exploration recorded here is not a fast or certified reset workflow.

Bench dependencies: arm3's wrist camera was module, front and side supplied the
fixed views, and the cable loop could contact green. Source endpoint heights and
grasp fractions remain trial hypotheses. Read hardware geometry at runtime.

## Tube8 retry after the failed tube7 release

Post-park inspection found tube7 outside the rack, despite the earlier visual
insertion judgment. This was reported as1212-0255-1. The same tube was regrasped
from its new table position with12.5mm aperture and a real lift. Reviewed actual
held endpoints gave1.5mm rim and0.3mm tip ray gaps. The selected righting turn
achieved9.74deg orientation residual. A subsequent actual tip measurement had
0.4mm ray gap and was used to approach green(2,8) from the unobstructed5x16 grid.

A25mm descent achieved22.1mm. The tube stayed in place when the hand loosened
to14.3mm; full opening then read69.2mm. It remained standing after the first
58.4mm rise. The cable was still near its rim, so an additional58.1mm rise was
executed before folding. This additional clearance is a response to the observed
cable, not a new universal motion threshold. Post-fold status is recorded below.

## Verified final result

Success: one open-lid microtube stands cap-end-up, pointed bottom down, in green
row 2, column 8. Front and side images after park02 show independent support
and no loose tube across the rack top. The final complete 5 by 16 grid had
12.9 mm pitch and 0.6 mm fit RMS. The selected tube/deck crossing mapped nearest
to (2,8); the adjacent (2,9) hole was visibly open. See final_grid01 and
identify_final01. Initial rack top was already clear, so no rack-top tube was
removed to a far-end destination.

Arm3 folded through the public park API. Its receipt reported reached=false,
worst joint residual 0.0484 rad; images show the folded zero posture. This is
not a claim of exact encoder zero. No other arm was leased or moved.

Earlier in this reset, green shifted but stayed flat. Two unsuccessful releases
left tubes beside it; one of these was recovered as the final standing tube.
Another attempted tube was set back mouth-down on the table. Some empty grasp
attempts nudged their source tubes. The blue rack and 50 mL tube were untouched.
The successful reset does not make the earlier releases successful.

Offline verification: test_workflow.py, two tests passed. They verify the
read-only combined measurement handoff and failure propagation, not hardware
success or autonomous replay. The final physical evidence supplies that check.
