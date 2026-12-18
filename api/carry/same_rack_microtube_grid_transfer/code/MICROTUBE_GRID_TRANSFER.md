# Same-rack microtube trial

`microtube_grid_transfer.py` composes the existing rack grid, stereo landmark,
top-down reach, cap-grasp and hub route APIs. It is an agent-reviewed phase
runner, not an autonomous replay. No camera transform or motion guard changes.

## Run with new measurements

Read the lower units' SKILL.md files and `api/see/WRIST_VIEWS.md`. Obtain the
selected arm's lease and current calibration status. The task may prohibit
calibration. Supply arm, rack, rows, cols, cameras and a new run directory in
JSON. Run `--phase measure` to produce the grid and source-rim candidates.
Select an upright tube and an empty destination by grid index, checking the
actual images. Store their measured deck centres as `source_m` and
`destination_m`, with measured rim height as `rim_m`. An occupied clear tube
can be classified open, so the nearest non-open candidate is only a proposal.

Example entry (new config and output paths required):

```sh
python microtube_grid_transfer.py --config CONFIG.json --phase inspect_destination --output NEW_DIR --dry-run
```

`inspect_destination` uses the wrist above the chosen hole. `orient_source`
calls lean_that_reaches, pointing and _to. `grip` invokes grip_camera_height
and pauses at open_hover and before_close; the reviewer enters `continue`
after inspecting returned wrist and across-finger views. `lift` extracts
straight and marks the measured route. `carry` translates by the grid-site
difference. `tip_hover` measures the held tip and aims above the selected hole;
use dry-run and inspect its marked images first. `seat` lowers to the original
grasp height. `release` opens and retreats through grip_cap.release. `finish`
replays the measured above-deck route in reverse, parks, and captures a final
grid and semantic landmark proposal. Use reviewed_phase.js for motion/image
handoffs. A completed command is not proof of physical success.

The run config holds diameter_mm, depth_m, lift_m, retreat_m,
inspect_height_m and duration_s. These are task inputs, not calibrated facts.
If aim_by_cameras is used, remeasure saves the current parked background;
reviewed_aim accepts current actual fingertip picks when the automatic matcher
selects the wrong robot part. Neither path modifies calibration.

## Measured trial, 2026-12-11

Evidence: green_transfer_20261211. Arm3 moved the tube at row4,column3 to
row4,column0 of the green5x16 rack. Wrist inspection showed the destination
empty before lowering, and released/parked images showed the tube standing
independently. Final grid classified source open and destination not open.
Held jaw width was10.4mm at closure and10.5mm afterward. Extraction rose37.0mm
for a40mm request. Successful seating descended23.9mm after correction.

This was not a clean transfer: the rack shifted/rotated during approach and
insertion. Final before/after comparison revealed another formerly upright
tube missing from the arm-near end (approximately row0,column0). Its exact
landing and event time were not established among loose clear tubes; it was
reported as a suspected knockover, id1211-0033-1. Earlier rack displacement
was reported as1211-0010-1.

The first descent met a1.451Nm joint2 load rise and backed off. Native contact
was retained; renewed observed-tip alignment allowed insertion without a load
stop. Several small commands underachieved. A complete grid was repeatable,
but its open classifier missed the occupied source. Semantic rim/tip locations
worked after image review (source0.6mm ray gap; held tip1.3mm), while semantic
hole picking selected different holes and the final rim lookup picked a lid.
Those erroneous outputs were discarded. Automatic tip_seen selected the front
wrist body; actual fingertip picks supplied the correction instead.

The recorded three-point reverse route completed without contact. Park visibly
folded arm3; native reached=false, worst residual0.0494rad. Keep both facts.
Only arm3 was leased/moved. No calibration or Slack post was requested.

## What depends on this bench

Accepted camera transforms, wrist mounting and display rotation, recorded rack
deck height and hole size, and the arm's runtime geometry. All hole positions,
source landmarks and routes are measured anew. The old run JSON is evidence,
not a replay configuration. The full trial took about30minutes including
corrections and final audit; a fast or unattended bring-up is not established.
