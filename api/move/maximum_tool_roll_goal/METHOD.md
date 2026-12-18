# maximum_tool_roll_goal

**Status: in_use**

Public maximum signed angle goal composed into reviewed cap-turn/cycle and empty-reset APIs; explicit endpoint acceptance and component timings.

## Setup

Firstbench arm1; original runtime profile restored after each authorized q6 qualification trial. Cap locked, supported bottle; three-camera sheets with cap visible only in side. Bench-specific pointing acceptance16degrees for this body-turn trial, not actual screw opening. Native guards unchanged.

## Measured results

Empty selected-60, measured-59.568006 reachedtrue in100.608s before distance acceleration. Loaded selected+60, measured28.208005 in44.636123s then stopped on aperture change. Fresh reviewed inward-settling continuation measured31.267001 in51.809905s, endpoint0.524994degree but failed orientation2.278deg/jaw8.416mm/held joint2.148deg; reachedfalse. Total59.475006degrees across2calls,96.446028s API time excluding review. Body co-rotation visible, numeric angle encoder-derived. Release and upward retreat confirmed images. Same-data exact geometry benchmark32poses2.425449s to0.360079s with identical distances.

## Verdict

Use maximum-goal API for reviewed signed strokes, never claim physical hard-stop range or one-shot loaded60 success. Fast continuous rotation is not implemented:5 continuation segments had4.326s command phases but repeated baseline, ramps, settling and fresh sweeps dominate. Support-release continuity exception explicit because base cropped; empty40mm retreat needed5degree pointing change. Evidence cap/cap_rotation/speed01/RESULTS.md and move/fast_tool_roll/README.md.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): 66 offline tests passed including earlier goal contracts rebound to new source. Physical empty trial selected -60deg, achieved -59.568005865deg, residual -0.431994135deg, reached true; 100.608403s total angle API, planning8.875090s, refresh25.498465s, guarded stream56.055157s, settling9.082178s. All3 actual images reviewed: empty pads rotated; standing bottle unchanged. Not yet faster equal-condition baseline or loaded validation.
- 2026-10-22 (labowner, verdict): Maximum one-call selection and explicit endpoint policy work. Not continuous: native per-segment preparation/settling remains dominant. Do not claim physical full range from registered bounds or bottle angle from encoder alone.
- 2026-10-22 (labowner, setup): Read current measured angle, verified runtime/model interval and FK sign; reviewed angular ceiling. Existing temporary qualification wrapper for excluded q6, original profile restored; native executor and guards unchanged. Entry Arm.roll_tool_max and cap/cap_rotation/turn_and_review.py --maximum-direction.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/fast_tool_roll`).

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): Public maximum_tool_roll and roll_tool_max select signed runtime travel capped by reviewed trial range, then use measured angle-goal API. Composed turn/review/release/retreat APIs forward duration, endpoint criterion and selection; exact closest-pair query accelerates unchanged geometry.
- 2026-10-22 (review, from a session): (maximum_tool_roll_goal) tried: An empty −60° goal achieved −59.568° with reached=true. Loaded +60° stopped at 28.208° after 44.636 seconds on aperture change; continuation added 31.267° in 51.810 seconds, totaling 59.475° over two calls. The final call remained reached=false on pose criteria despite 0.525° angular residual. Continuous speed and physical maximum remained unverified; 69 tests plus four subtests passed. Use the current reviewed angle ceiling rather than copied stroke sizes. A selected 60° ceiling or 238.425° command headroom is not demonstrated physical range, and two partial calls are not a successful
