---
name: green-near-supported-rack-relocation
description: Reposition a supported microtube rack into usable arm reach using current grids and reviewed side pushes.
---

This run extends ../purple2_transfer_20261211/run.py, which calls the shared rack-holes, tip-in-cameras, top-down-reach and native Cartesian APIs. All new run files stay in green_near. Configured points are run records, never reusable targets.

## Fast start in a new place

1. Read runtime robot facts and existing camera calibration readiness. Acquire only the task's table. This task prohibited calibration and right-table control.
2. Run `grid`; inspect both overlays and every site's base-axis radius. Choose an empty wall segment from the current grid, away from standing tubes.
3. `plan_edge` computes the wall approach and normal from measured row centres. `rack_approach` uses the runtime gripper tip and pointing API. Review the fingertips with `aim_eye` as needed.
4. Lower outside the wall. A deck-edge contact can require `side_reseat`, composing a configured outward move and descent through the existing correct phase. It does not change calibration or native guards.
5. `rack_push` makes one configured supported slide. Review rack rotation, tubes and cables. Push near a long-side end when radial length must shrink by turning; a centre push may instead leave the rack pointing radially.
6. `rack_finish` withdraws and measures a fresh full grid. Iterate from current observations. `park_table` calls the existing park phase for the explicitly configured arms; release the table through the hub after final imagery.

Example: `python carry/right-bottle-from-reviewed-cap/green_near/run.py --config CURRENT_CONFIG.json --phase plan_edge --output NEW_RUN/plan --dry-run`. Motion phases use the existing reviewed_phase.js host wrapper to return phone-visible snapshots. Required parameters are explicit in config.json; do not replay its saved target coordinates.

## Measured trial, 2026-12-11

Initial full 5x16 hole range: 43.1–51.3 cm from arm3 base axis. First inward slides rotated the rack radially, producing 20.6–40.2 cm at check09. A long-side end push, after reseating outside the deck, reduced the spread: check12 22.2–35.1 cm, check13 23.1–33.7 cm. These are image-derived measurements, not commanded displacements. Three standing tubes are visible in final side imagery; yellow rack appears unchanged. End-state park and release receipts are recorded separately.

Lower04 touched the upper edge, triggering native load stop with joint2 load rise 1.40 Nm and 22.8 mm residual. Marked as a collision. A 35 mm outward relief followed by 22 mm downward command established side contact; subsequent 40 mm pushes turned the rack while supported. Small far-end pushes had previously skimmed or missed the side and wasted time. Whole task took about half an hour; this is supervised experimental relocation, not a clean autonomous replay.

## What depends on this bench

The accepted front/side transforms, green rack detection and runtime gripper mounting. No transforms, arm poses or guard changes are embedded in this adapter. Stereo fingertip review measured roughly 1 mm ray separation and 2–7 mm kinematic discrepancies during this run. Transparent tubes require actual image review; hole-open classification alone does not count upright tubes. Rack rotation and wrist-cable contact must be reviewed after each supported push.
