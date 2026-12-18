# bench-camera-accuracy

**Status: tried**

Compare three registered fixed cameras, a locally fitted D405 and module2 on six left-table points. Use reviewed colour landmarks, five fresh frames per view, a 7x7 depth patch, hand-eye from grid and table, plus closed-tip references. Entry see/bench-camera-accuracy/scripts/score.py RUN RESULTS and scripts/report.py RESULTS.

## Setup

See labowner see/bench-camera-accuracy/SKILL.md and REPORT.md. Calibration stays in the unit. Arm4 only, closed fingers. Offline reduction works without acquiring an arm.

## Measured results

Arm4 2026-12-16, 10 poses / 589 hole centres, 1.87 px RMS, 2.32 px held-pose RMS, table residual 3.08 mm. Paired touch differences H/Z 2.79/0.86 mm on the mark and 1.50/0.18 on clear. Clear face errors H/Z mm: far depth 27.9/37.2 at 100% coverage, near 51.8/52.3 at 29%, colour stereo 4.7/4.9. Front+side 85–183 mm horizontal as installed. Cap contacts retrospective. All 48 cells and 240 attempts in labowner see/bench-camera-accuracy/results.

## Verdict

Use wrist colour stereo on clear plastic, far D405 depth on opaque targets. Check fixed registrations. The rack rocked on a rejected repeat. Use stable surfaces for repeatability. Supervised benchmark only.

Tried by labowner on 2026-12-16; last updated by labowner 2026-12-16.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/see/bench-camera-accuracy/scripts`).
