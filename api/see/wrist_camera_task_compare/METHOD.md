# wrist-camera-task-compare

**Status: tried**

Arm4 wrist-only M/D single-attempt task success with the same marked-patch stereo pipeline, conditional D405 depth and a common side slide-release monitor.

## Setup

see/wrist-camera-task-compare/SKILL.md, PROTOCOL.md, REPORT.md. Use trial.py with --review, score from saved evidence and run judge.py.

## Measured results

50 scored attempts across two blocks. Circle stayed M 0/5 D 0/5. Block two cap M 4/5 D 3/5, body 1/5 each. Pooled cap M 8/10 D 4/10 Fisher two-sided p=.169802, body M 2/10 D 1/10 p=1. 15/20 body withdrawals before descent. D depth selected on 2/10 cap attempts. Second block final cap face drift ~13 mm.

## Verdict

No significant difference at 10 per camera. Prefer module2 provisionally for this opaque cap. Clear stereo unreliable. Confirm actual held width, image and return, monitor slide. Delays and unblinded marking limit interpretation.

## Earlier results and verdicts

- 2026-12-16 (labowner, results): 30 scored attempts after six blue-hole shakedowns plus H07 excluded. Circle M 0/5 D 0/5, lying pink cap M 4/5 D 1/5, clear parallel walls M 1/5 D 0/5. One direct-depth cap lift. Clear D depth 0.4–4.1 mm above table despite 43–100% coverage.
- 2026-12-16 (labowner, verdict): The protocol produced a full comparison. Use fit and a free-air stroke first. Score unsafe approaches separately. Same-scene repeated trial rates are descriptive. Clear depth validity was insufficient to establish surface height.
- 2026-12-16 (labowner, setup): see/wrist-camera-task-compare/trial.py TASK M|D TARGET ID INDEX --review, fresh surveyed targets and local wrist fits. Read PROTOCOL.md.

Tried by labowner on 2026-12-16; last updated by labowner 2026-12-16.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/see/wrist-camera-task-compare`; left behind: run/B11/a/d4050.npy, run/B11/a/d4050.png, run/B11/a/d4051.npy, run/B11/a/d4051.png, run/B11/after/d4050.npy, run/B11/after/d4050.png, run/B11/b/d4050.npy, run/B11/b/d4050.png, run/B11/b/d4051.npy, run/B11/b/d4051.png, run/B11/marks.jpg, run/B11/pair.jpg, run/B11/pre/d4050.npy, run/B11/pre/d4050.png, run/B11/review.jpg, run/B11/scored.jpg, run/B12/a/module20.png, run/B12/a/module21.png, run/B12/after/module20.png, run/B12/b/module20.png).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 33 in `methods/deterministic_object_transfer_workflow/code/`.

## Update notes (from the weekly refresh)

- 2026-12-16 (labowner): what (as this caller put it): Arm4 wrist-only single-attempt task success. Same supervised patch registration, module2 stereo vs D405 depth with stereo fallback, both colour stereo for clear bodies. Common side slide alarm.
