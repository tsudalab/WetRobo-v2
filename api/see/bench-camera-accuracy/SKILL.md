---
name: bench-camera-accuracy
description: Measure fixed and wrist camera point errors against light fingertip contacts, including D405 hand-eye, aligned depth and motion stereo.
---

# Bench camera accuracy

Read [REPORT.md](REPORT.md) and [the 48-cell table](results/TABLE.md). From this unit, replay the numeric summary without hardware using `python3 scripts/report.py results` and `python3 scripts/test_results.py`. To recompute pixels with the raw images present, use `python3 scripts/score.py run results`, `python3 scripts/audit.py run results`, then rerender. Retrieve archived raw data with archive_fetch if needed.

## Fast start in a new place

1. Read the site instructions, notes, current arm profile and calibration status. Use find_api and the empirical image calibration workflow. Check a fresh snapshot. For this task lease only arm4 for 3000 s, renew during the study, and leave its neighbours alone. Confirm empty closed fingers. Do not reuse the saved motion requests.
2. Create a new run and results folder. Use `python3 scripts/study.py arm4 NEW_RUN STEPS.json`. A step list such as `[{"id":"fixed","cams":["front","side","orbbec"],"n":5}]` captures only. For motion add `tip` in mm in the profile’s level table frame, `axis` in that frame and `seconds`. Use `--dry-run` with a separate output folder to preview each Cartesian goal from the current pose. Give every step a unique ID. Use the hub’s home and park actions as appropriate.
3. Capture at least eight translated and tilted poses showing the grid and bare table. Request `"cams":["d405","module2"]` for paired views. Routine hovers use D405 alone. Mark the four centres in NEW_RUN/corners.json in index order (0,0), (15,0), (15,4), (0,4). Run `python3 scripts/geometry.py solve NEW_RUN PITCH_MM APPROX_X APPROX_Y YAW_RAD DECK_Z`, check each grid.jpg and dominant table plane, then run `python3 scripts/geometry.py anchor NEW_RUN`. Compare the red outlines in fixed/*_grid.jpg with the real holes before using the fixed estimates. For module2 mark half-size upright pixels in mcorners.json from (15,0) across four rows then (14,0) toward (0,0), using null for gaps. Run `python3 scripts/geometry.py module NEW_RUN`.
4. Collect five fresh pictures per measured view with `"n":5`. Include `surface_mm` (estimated target Z above the profile table) on each pre-touch hover. Inspect below.png for the point vertically below the closed fingers. To revise Z, run `python3 scripts/geometry.py under NEW_RUN VIEW Z_MM`. Use a separate step with `touch_mm` for the light descent and `clear_mm` for withdrawal. The study requests vertical withdrawal on detection and on a completed descent without a stall. Check measured clearance before lateral travel. Each probe saves D405 and side views after withdrawal, plus contacts.json from the descent log. Use `study.py trace` only to reprocess a log. Repeat on stable surfaces. Park, check fresh images, release, and record the outcome.
5. Create a fresh selections.json following [the example](results/selections.json), including touch IDs, signed grid offsets and upright view coordinates. Omit unseen views. Run score, audit and report with the new folders. This supervised run took about 40 minutes through folding, including exploration and review.

## What depends on this bench

The layout of the 16 × 5 green rack, pitch, named camera streams, module orientation, mounted camera offsets and target visibility are local. Remeasure them. The rack rested unevenly and rocked under one probe. The caps needed visual review because the automatic stall detector was insensitive to the light contact. No camera registry changes are made. Built on labowner’s rack-holes and the hub’s tip-in-cameras, touch-height and multiview routines.

## Hindsight

### 2026-12-16 · Left table

* The lying tube was absent. Use the top of a standing blue cap and the broad upper face of a lying clear flask when those are the reviewed substitutes. Identify the exact surface in every view.
* The D405 had intrinsics only. The module centre overlay lacked metric rays. Fit both mounts from the same grid sweep. The readiness entry in results/audit.json identifies the arm in the published run. Recheck the mounts on a fresh scene. The module took several seconds per frame, so request it only for its fit and measurement bursts.
* Front replayed old marks at 2.35 px RMS yet missed current points by 117–156 px. Orbbec also missed by over 100 px where measurable. The cause remains unresolved. Compare stationary grid overlays and fresh timestamps before interpreting the fixed views. Reacquire in the full wrist view when a coarse seed falls outside it, and count that handoff as missing (B and the mark here).
* Orbbec could not resolve the holes or mark and gave no clear-face depth. Far D405 returned every clear-face pixel yet missed Z by 37.2 mm. Compare colour stereo on the same physical face and report depth coverage separately from accuracy.
* The rack bridged a support and rocked on a repeat. Use the table mark and a supported flat face for repeats. Exclude disturbed trials. The first clear probe and both caps lacked a stall. Keep the minimum separate from onset, review independent contact imagery and joint history, and leave unsupported references missing. The blue tip moved 10.6 mm sideways, so treat its centre as provisional. Check the measured drift even when the initial cross looks centred.
* A long vertical retreat was unreachable from one rack pose. Replan a shorter vertical lift from measured feedback before translating. A capture batch also exited with status 143 between poses for an unknown reason. Check stop status, the last receipt and current pose, then plan any remaining steps from the current state. Never replay an uncertain command.
