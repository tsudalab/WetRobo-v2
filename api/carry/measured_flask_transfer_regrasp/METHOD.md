# measured_flask_transfer_regrasp

**Status: tried**

Runtime-localized flask grasp, approximately 50 mm carry, visually verified support release, and fresh regrasp; payload-aware Cartesian sweeps and complete primitive recordings.

## Setup

Own lease; accepted camera calibration and runtime tool/vertical; near-horizontal closing axis; native contact/timed grip APIs. Supervised warm start, same flat support. Run-local appearance exemplar reuses hub vision; no saved target pixels or joint replay. carry/flask_cycles/SKILL.md.

## Measured results

2026-10-13: 2 transfer/regrasp cycles completed with one regrasp retry. 3 visually successful grasps / 4 close-lift attempts. Cap-reference horizontal displacements 48.613 and 58.095 mm, height-plane hypotheses/calibration limits retained. First destination auto reacquired; return needed fresh manual SAM points. Stable frozen aperture 0.3086 did NOT establish grip; flask remained on table. Recovery added 6.228 mm descent to modeled 2.037 mm finger height, closed at ratio 0.3814 and lifted visibly with 38.962 mm jaw rise. Native guard thresholds unchanged. Recorded primitive totals 176.2 and 287.9 s include preflight/retries, omit development gaps and one missing retreat recorder; not clean speed benchmarks. 27 offline tests passed across contact-seek and cycles.

## Verdict

Useful supervised workflow and failure evidence. Measure grasp depth, verify lift visually, include carried body in clearance and choose adequate lift before horizontal carry. Not certified zero-start replay, autonomous loop, universal success rate or new-lab transfer. Exact-pixel review API extended for articulated refusals and tested offline; those reviewed recovery dispatches did not move because evidence expired; eventual fresh native scene passed.

Tried by labowner on 2026-10-13; last updated by labowner 2026-10-13.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/flask_cycles/export`).

## Update notes (from the weekly refresh)

- 2026-10-13 (review, from a session): tried: One supervised grasp had zero joint displacement during closure and 0.888 mm lowest-fingertip rise. The subsequent jaw rise was 38.113 mm, opening ratio was maintained, and an image confirmed the held flask. Autonomous repetition, placement and holding durability were untested. Use as a demonstrated grasp-and-lift starting point, with fresh observation and validation for subsequent transfer phases.
- 2026-10-13 (review, from a session): tried: Completed two transfer/place/re-grasp cycles with 48.6 mm and 58.1 mm cap displacement. Grasps succeeded in 3 of 4 attempts; an empty grasp recovered after 6.2 mm additional descent. A trial-local cap appearance exemplar enabled automatic re-detection at 1 of 2 destinations. No measured speed improvement or cross-lab result was reported. A physically demonstrated transfer procedure with remaining detection interventions and grasp-depth sensitivity; repeat trials before claiming robust automation or portability.
