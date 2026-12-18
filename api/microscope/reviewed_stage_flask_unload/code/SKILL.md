---
name: microscope-to-table
description: Supervised removal of a closed flask through the open side of a microscope stage, with wrist review and a shared top-down reach check.
---

# Move a closed flask from the microscope to the table

One visually verified transfer on 2026-12-15. Each phase needs current observations and a new output directory. No autonomous replay has been demonstrated.

## Fast start in a new place

1. Review calibration readiness, current tool geometry, stage opening, overhead obstacles and available wrist views. Use the current site's accepted measuring camera for each arm.
2. Run `python3 stage_reach.py OBS PICKS.json OUTPUT` on a snapshot observation. Supply `arms` and `picks` keyed by landmark. A pick is an upright pixel pair followed by optional heights in metres above the table. Use height 0 for the table footprint. With no heights the survey samples depth. Inspect review.png and survey.json. Check the shared landing area with top_down_reach at working finger heights.
3. Use reviewedPhase from carry/right-bottle-from-reviewed-cap/reviewed_phase.js with script set to unload_phase.py, the arm, cameras, phase, config path and output path. Preview with dryRun true. The equivalent Python preview is `python3 unload_phase.py --phase move --config CONFIG --output NEW_DIR --dry-run`. It reads the current arm under your lease. Use the snapshot wrapper for execution and inspect the fresh views after each phase.
4. Supply arm and duration_s. For move, path_mm rows specify jaw forward, left and up in the local table frame, optionally followed by yaw, downward pitch and axial roll in degrees. Three entries preserve orientation. Use mark_before at entry. Review the real finger gap from the wrist and the opposite side. Keep the flask stationary as the fingers straddle the closed cap. Use a per-finger review for close. Record the measured width and inspect the lift before carrying.
5. Lift clear first. Take the loaded gripper out through the opening at raised height with move and verified_payload true. A literal back over the lift would descend onto the stage. The optional back and exit shortcuts were not tested in this transfer. Review the full flask when changing direction. Lower until the broad face rests on the table, open with grip and grip_ratio, withdraw empty and park. Check placement and reach again with the arm clear, then release the lease.

The observed first run took about 17 minutes including visual reviews and setup. Run records under unload_1215 are evidence only. Recompute all poses.

## What depends on this bench

Head provided per-arm calibration. Phone5 gave visual context only. Arm2's module4 showed the cap and pad during entry. Cap depth sampled from head alone was misleading. The wrist and opposing view resolved the approach. The observed finger direction differed from the projected model. Check it in free space before entry. The ordinary grip command stopped at 37.5 mm and the gap read 37.4 mm after a measured 20.2 mm rise. These observations describe this flask and grasp. The tabletop reach check models a vertical approach, with no swept clearance guarantee.
