# reviewed-cap-turn-and-journey

**Status: in_use**

Entry cap/cap_rotation/turn_and_review.py::turn(session,angle_deg,review): shared angle-goal adapter plus all-camera snapshot and explicit ordered journey credit in one result; --record-reviewed finalizes actual visual review without motion.

## Measured results

Live return38_3b +37.536998deg, return52_4c +51.371997deg (time budget, partial), return54_5b +53.508002deg reached54 within0.491998deg. All3 actual panels reviewed, bottle body corotation visible in side. Same API credited each; current outbound359.703006, return255.251013, remaining104.748987. Encoder-based angles with visual attachment assumption, not independent bottle-angle metrology.23 tests passed including new log-collision no-dispatch and interrupted dispatch marker cases.

## Verdict

Use integrated API on next loaded turn. Full360out/360back not yet complete. Arm currently empty after supported release12 and empty_reset12 (-53.502006deg excluded). Motion withheld because actual RS shows person beside arm; awaiting clearance. Commit8c24bb26c promoted20261022-labowner-0bd826; collision fixba6a8d6d7 promoted e206e9.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): Live return52_3_api actual13.916005degrees before fresh-sweep refusal; every returned panel inspected, body co-rotation reviewed, sameAPI updated return112.834015degrees.39offline tests+4subtests cover combined motion/accounting APIs.
- 2026-10-22 (labowner, verdict): Reusable reviewed workflow, no automatic image approval, empty resets excluded, not independent bottle metrology or completed720deg.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/reviewed-cap-turn`).

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): Single session API turn_and_review.py combines reviewed supported-cap turn, all-camera evidence and ordered outbound/return ledger. Separate record-reviewed action in same API credits actual image-reviewed attachment without motion; no separate rotation_journey command or manual ledger edits.
- 2026-10-22 (review, from a session): (reviewed-cap-turn-and-journey) tried: Final outbound total was 359.703006° and return total 359.404015°, accepted under explicitly adapted ±1° task endpoint tolerance. Residuals were 0.296994° and 0.595985°. Images supported cap/body co-rotation; totals were wrist-derived, not independent bottle-angle measurements. The bottle was released standing independently. Use for approximate ordered rotation with explicit endpoint tolerance and actual attachment review; this result does not establish continuous 360° motion, rapid spinning or cap opening.
