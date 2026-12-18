---
name: wrist-camera-task-compare
description: Compare module2 and D405 wrist-only actions on the same targets with a supervised single attempt, slide release, and per-trial image and motion audit.
---

# Wrist camera task comparison

Read [the protocol](PROTOCOL.md) and [report](REPORT.md). From this directory run `OPENBLAS_NUM_THREADS=1 python3 -m unittest test_compare` offline. Regenerate the measured tables with `python3 -c "from judge import *; report_tables(Path('run')); diagnostic_rows(Path('run'))"`. Images stay with each run in the workspace or its archive.

## Fast start in a new place

1. Check notes, calibration status and fresh landmarks with the empirical calibration workflow. Lease just the requested arm, renew during the run. This study uses arm4 only. Check both audited wrist fits in bench-camera-accuracy against the current mounts and read the current tip and jaw profile. Scope the first hover from a current survey. The supplied target and feed files document this experiment and need new measurements after a scene, tool or controller change.
2. Start with tool fit and motion. Use fit.py with the tool mesh and a measured rim. Run precision.py in free space next to the intended target. Compare commanded and settled EE, tool axis, tip and single stroke in drill.json. Rehearse a new roll with flask.py air. Frame coordinates are table-aligned millimetres. Use survey.py and flask.py plan for view previews.
3. Give trial.py the task, M or D, current target JSON, fresh ID and zero-based index. Use `--output NEW_RUN` and first preview with `--dry-run`. Use the same arguments with `--review` for live supervision. Use M D D M repeatedly in each task. No other arm or fixed observation in the approach. Do not reuse old marks.
4. Use each full resolution frame from a/ and b/ (pair.jpg is a cropped contact sheet). Atomically supply pick.json in the ID directory as [[uA,vA],[uB,vB],[uAlongAxisA,vAlongAxisA]], omitting the third point for positioning. Review marks.jpg and localization.json. Signal proceed.json with true. With inspect_pre present before proceeding, review pre/ and write hover_review.json with descend and note. A single stroke follows an affirmative review. On a grasp inspect the assigned wrist before closing. For review.json supply left and right observations, close (boolean), note, watch ([x,y] on watch.jpg over a visible end of the flask clear of fingers), and half (patch half-width). Automatic release ends the trial. Otherwise inspect closed/ and width, supply lift_review.json with lift (boolean) and note. Review lift, back and after photographs. A miss ends the attempt. Recover displaced objects separately and remeasure.
5. Use audit.judge_grasp or audit.judge_circle with the new trial directory and a separate review mark. Read trial.json and verify the outcome before recomputing judge.report_tables. Record the trial IDs, changed poses and timing. Withdraw clear when empty, fold, verify in a fresh picture, and release the lease.

## What depends on this bench

The camera models, sensor names, resolution and cropping, recovery postures, side view and slide patch scale, table origin, tool profile and motion corrections are local. Refit on a changed mount. Both wrist poses and target orientation are measured anew. The arm4 CLI, clear plastic flask, ribbed cap, dish and racks describe this run. Never replay the original paths as a new trial.

## Hindsight

2026-12-16, arm4. The green target and even the largest empty blue opening could not accept the full tip envelope with scoring clearance. Start with fit.py at the required penetration depth. The first direct descents drifted sideways. Rehearse stage, settled Arm.move_to hover and one short stroke at the actual working radius and roll. Save both flange and tip errors. One preflight does not guarantee contact at the target. A loose speck disappeared, so preserve surrounding landmarks on the first image for a registered circle.

A shallow-looking cap band can reconstruct behind the ribs. Two deep open descents rolled the flask on the bench. Review the shoulder at hover and use the shallower approach for this geometry. Score such a miss even when no squeeze is made. Subtract observed lateral lift excursion during return. The side patch can follow a moving finger. Choose a high-contrast end of the object away from both pads and record the watch frames. A nonzero width without a matching lift picture is insufficient. Module2 may crop one open pad. Record inferred clearance separately from direct visibility.

Several runner processes exited without finishing. Check for a stop, the live pose and native receipts. Never repeat a dispatched stroke. Use flask.py resume-hover only for a stationary interrupted hover before the descent, or finish for missing bookkeeping after withdrawal. The ready-made timed grip needed arm4 torque headroom that was missing. The public aperture ramp in slide.py permits immediate reopening during the close and records alarm latency.

Use `--at-second-view` only to finish the missing second exposure from the unchanged second hover after interruption. Keep the first image and original ID. A completed release with no withdrawal can use `flask.py finish-open RUN/ID` after checking the measured open aperture and support. When a hover miss is already withdrawn but still rolled, `flask.py finish-miss RUN/ID` restores the viewing orientation and saves the result. Do not use either to repeat a descent, closure or lift. This arm took around two minutes per supervised attempt.

For the clear body the aligned depth patch could be 100% valid and still only 4 mm above the table. The body has several nested visible edges. Mark the same physical surface in both poses and distinguish a cold start from repeated views of one layout. A short stereo baseline can leave even a submillimetre ray gap with a badly biased height. Count unsafe solutions separately from failed closures.
