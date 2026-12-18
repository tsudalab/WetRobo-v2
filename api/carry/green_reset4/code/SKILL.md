# Standing microtube rack transfer: green_reset4

Task adapter for the operator's arm3-only yellow-to-green reset, written
2026-12-11. Uses the current hub implementations of rack_holes,
tip_in_cameras, grip_cap and top_down_reach. Read the current benchmark
`benchmark/tasks/move_microtube_to_hole_grid.json` first. This does not
right lying tubes or implement a new controller.

## Workflow

Run `python3 run.py PHASE --config CURRENT.json --output NEW_DIRECTORY`.
The run inputs contain freshly measured points and indexed source/destination
holes. The saved JSON files in this run are evidence, not replay targets.

1. Read calibration status without calibrating when prohibited by the task.
   Acquire only the authorized arm, with its requested lease duration.
2. `deck`: triangulate a distinctive deck corner with reviewed stereo picks.
   `deck_height_from_point` returns **millimetres**, not metres.
   Record the rack using the hub object tool, then `grid` for both racks.
3. Inspect grid overlays. Yellow colour selection can choose cardboard;
   use the existing `image_regions` parameter for the reviewed rack region.
   A partial grid must retain its physically reviewed row/column origin.
4. `source`: select the standing rim, associate it with the indexed hole.
   Review the eye picture: the generic model picked a hinged lid in this run.
   Reviewed stereo rim picks resolved the source independently.
5. `hover`: inspect the destination empty, then hover over the source with
   `aim:true` for `toward_by_eye`'s middle of three observations.
6. `grip`: call the current camera-height grip with interactive reviews.
   Launch with a PTY: the open-hover and before-close prompts require the
   agent's `continue` after inspecting current wrist and fixed-camera images.
   A non-PTY launch reaches EOF; do not assume it closed.
7. Inspect wrist centering independently. In this run the fixed-camera
   residual was1.1mm but the wrist showed about7mm offset. `adjust` lifts20mm,
   applies a supplied measured/inferred sideways delta, and returns using
   one native path. Review its actual effect; `close` calls close_reviewed.
8. `transfer` (PTY) lifts30mm and waits for lift review, carries and waits
   for carry review, then calls the benchmark's offset/lower routine. It
   includes `deck_delta_m = destination_deck - source_deck`. Review actual
   seating before separately invoking `release`. Encoder depth is evidence,
   not independent proof of insertion.
9. `release` opens and rises via grip_cap.release. Inspect wrist and a fixed
   view. `park` calls home then park; inspect fresh grid and upright tube,
   release the own lease, and report outcome with unit-specific evidence.

## Measured in this run

- Yellow deck31.2mm, pitch13.1x12.9mm, median detected hole11.1mm.
  Five rows and sixteen columns visually counted; usable fixed-camera grid
  spanned the first twelve columns from its visible near end.
- Green grid5x16, pitch12.8mm, recorded deck27.9mm.
- Selected source yellow(4,8), planned destination green(1,6).
- Centered grip10.6mm; lift27.28mm; retained width10.5mm after insertion.
- First descent reached0.18mm above pickup depth after deck adjustment.
- Source rack relocation was unnecessary. Final outcome and exact destination
  belong in the final verification/report, not the intermediate seating flag.

## Final physical result

One tube verified upright, cap end up: yellow(4,8) to **green(0,6)**,
one row nearer the arm than planned. Post-release wrist imagery and post-park
front/side images show independent support. Reviewed stereo rim measurement
has0.6mm ray gap,39.8mm height above table, and2.52mm horizontal distance to
green(0,6), versus10.53mm to planned green(1,6). The automated final eye picked
the hinged lid, so its nearest-hole result is not the final verification.

No commanded rack relocation and no observed fall. Before/after fitted sites
differ by median0.23mm yellow and0.74mm green, consistent with fit variation;
no visible rack shift. Arm3's public park folded it and the lease was released.
Its receipt retained a0.0484rad largest residual (`reached:false`), comparable
to the0.0491rad folded-state residual at acquisition; no joint commands or
tolerance changes were used.

Evidence: `tube1_close01`, `tube1_transfer01`, `tube1_release01`,
`final_grid`, `final_rim01`, `audit01`, `park01`. Final image:
`state/analysis/labowner/snapshot-1796971243784293616/snapshot.png`.

## What depends on this bench

This task adapter selects arm3 and front/side/module as explicitly requested.
Tool length and vertical come from its runtime profile. Rack corner picks,
colour regions, wrist scale, and source/destination positions require fresh
review if the scene changes. It is a supervised task recipe, not certified
autonomous replay or a portable calibration procedure.

## Fast start in a new place

Read that site's arm/camera registry and replace this task adapter's arm and
camera selection with the authorized hardware; retain the shared APIs. Measure
the rack deck and grid, identify a standing tube, review wrist centering, then
run the grip/transfer/release sequence. No cross-site startup time measured.
