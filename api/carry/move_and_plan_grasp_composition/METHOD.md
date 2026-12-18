# move_and_plan_grasp_composition

**Status: in_use**

Entry carry/bring-culture-bottle-front/scripts/move_and_plan_grasp.py imports translation planner, reviewed mover and measured grasp planner once each, automatically hands over candidate, returns durable per-stage receipts and image links.

## Setup

Runtime session arm/camera/roots/solver; fresh reviewed landmark measurement, named age threshold and per-call lifts/tilts/yaws/index/motion phase. Commit76a91344c.

## Measured results

19 robot-free tests passed. Live composed24/composed27 ran in30.0599/34.0231s, no motion errors; native residuals3.14/9.00mm preserved as goal_unconfirmed. Post-composed27 per-finger review, close29 at27mm and lift30 images verified full flask rose; carry31/32 retained attachment. Exact approach goal attainment and table placement are not claimed by API.

## Verdict

Useful physical integrated approach continuation verified; never retries uncertain dispatch or certifies grasp from pose alone.

## Earlier results and verdicts

- 2026-10-24 (labowner, results): Real align55 all three stages10.1772s; actual displacement[-45.2,18.4,14.7]mm; residual1.60mm and goal_reached=false retained.14 related tests pass. Prior invalid plans did not move; tested capture error after motion retains actual receipt without retry.
- 2026-10-24 (labowner, verdict): Use on subsequent reviewed corrections and remeasurements. Candidate is not a contact verdict. Current bottle safe standing inward, cap grasp and loaded360rotation still pending.

Tried by labowner on 2026-10-23; last updated by labowner 2026-10-24.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/bring-culture-bottle-front/scripts`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 2 in `api/carry/measured_grasp_plan_composition/code/`.

## Update notes (from the weekly refresh)

- 2026-10-23 (review, from a session): (move_and_plan_grasp_composition) in_use: Used physically in align55/56 with 14 related tests passing. Align55 completed all three stages in 10.1772 s, measured displacement [-45.2,18.4,14.7] mm and returned five image links while preserving the 1.60 mm residual and goal_reached=false. Interrupted motion or capture failure retained the receipt and prevented automatic retry. Cap grasp and loaded rotation remained unfinished; promotion requested. Use to obtain one measured motion-and-grasp-planning result; inspect its physical verdicts rather than equating software-stage completion with grasp success.
- 2026-10-24 (labowner): what (as this caller put it): Existing entry extended with plan_landmark_and_move: import fresh landmark planner then guarded mover; automatic candidate handoff and one durable result with stage decisions, numbers and image references.
- 2026-10-24 (review, from a session): (move_and_plan_grasp_composition) in_use: Nineteen robot-free tests passed. Live stages took 30.0599 s and 34.0231 s, with endpoint residuals of 3.14 mm and 9.00 mm retained as goal_unconfirmed. Subsequent approximately 27 mm cap closure and whole-flask lift were visually verified. Commit 76a91344c; promotion 20261024-labowner-d4b373 requested. Reuse for landmark-based approach planning and execution; useful grasp continuation does not turn an unconfirmed endpoint into a precise arrival or certify placement.
