# Green rack reset trial — unsuccessful placement

This is an experimental composition, not a proven reset skill. Trial: 2026-12-11,
labowner, left table, arm3 and arm4 only. Two lying microtubes were picked up and
lifted; neither has a verified final upright green-rack hole. Do not replay the
saved configurations: their points, leases and image selections belong to this run.

## Entry and reuse

`run.py --config CURRENT.json --phase PHASE --output NEW_DIR [--dry-run]` calls
the common `right_capped_tube`, `tip_in_cameras`, and `rack_holes` modules. Use the
existing `reviewed_phase.js::reviewedPhase` tool-host adapter to pair each physical
phase with MCP snapshots. `find_api` searches for lying-tube righting and handoff
found these existing primitives; the wrapper adds only measurement handoffs and
current-state target arithmetic. It introduces no guards or calibration changes.

`reviewed_source` projects reviewed normalized upright-image endpoints onto a
supplied height above the table. Height remains a hypothesis unless measured.
`reviewed_held` triangulates named landmarks. `place_from_tip` translates from a
reviewed tip to a freshly measured grid site. `place_landmark` does the same for
a named measured landmark and an explicitly supplied height above the deck.
`align_jaw` uses the current public jaw geometry. `table_transfer` composes an
upward move, translation and descent through the existing Cartesian path API.
`lift_and_measure_lid` composes empty retreat with the existing single-camera
plane locator; its returned part identity still needs image review.

## What worked and what failed

- First body pickup: reviewed side-plane source length 35.3 mm; close stopped
  at 9.1 mm, lift raised the flange 77.1 mm. Second pickup closed at 8.9 mm and
  visibly lifted the tube. These are pickup results, not proof of rigid attachment.
- The first rotation receipt was 3.34 degrees from its requested orientation.
  Subsequent images did not establish a usable, rigid cap-to-tip direction.
  A later carry returned 23.46 degrees of rotation error. The tube appeared along
  the fingers. Source direction and commanded rotation are insufficient evidence
  of the held tube's direction; identify the actual open mouth and closed cone.
- First rack release at 15.5 mm opening retained the tube at the finger/cable
  region. It came back up during withdrawal. Opening to 44.8 mm freed it, but it
  fell beside the rack; there was no new upright tube after the hand cleared.
- The green rack translated/rotated during these attempts. Side-only grids
  before and after returned complete 5 by 16 layouts, about 13 mm pitch, with
  0.55–0.60 mm fit RMS. Occluded fits returned incomplete 14-column layouts.
  The origin/count direction changed between fits: review the marked grid before
  interpreting row/column. No final successful row/column is claimed.
- Arm4 lid-handoff alignment stopped on native joint-2 load rise 1.40 Nm,
  backed off, and did not reach the lid. It was withdrawn upward and parked.
  The large grippers and camera mounts obstructed this particular handoff.
- A direct lid pickup closed to 0.0 mm. A 12 mm downward request moved only
  about 3.8 mm. Subsequent single-camera lid selection remained ambiguous among
  the transparent body, rim and lid. No lid-supported lift was demonstrated.
- Arm4's park finished visibly folded, but its receipt said reached=false with
  0.0559 rad worst residual, similar to its acquired zero-state residual. Report
  that distinction; do not silently turn it into an exact-zero claim.

## Fast start in a new place

1. Read current arm facts and camera status. This trial used accepted front and
   side registrations unchanged and performed no calibration, as requested.
2. Inspect the complete scene, identify one tube's mouth, cone and hinged lid,
   and obtain fresh source measurements. Resolve part identity before reusing
   the body-direction calculation.
3. Supply current targets and leases to the composition. Use dry-run reports to
   inspect native position/orientation outcomes, then review actual grasp/lift.
4. Measure held direction after pickup and after orientation changes. A transfer
   still needs a demonstrated way to preserve or reacquire the required grip.
5. Remeasure the rack after displacement. Verify independent upright support
   after release and withdrawal, then park/release the arms and report outcomes.

The trial took roughly 45–50 minutes and did not complete insertion. It is not a
fast-start performance benchmark. Bench-dependent details include calibrated
fixed cameras, the green rack's registered deck height, stock finger geometry,
unsecured wrist-camera cables and the observed motion shortfalls. The source
plane, stereo landmark identities and rack occupancy all needed visual review.
