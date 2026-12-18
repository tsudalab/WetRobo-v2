# single-view-stage-support-release

**Status: rejected**

Entry: microscope/microscope_stack/release_reviewed_support.py. Trial used fresh hash-bound manual support review plus public one-second gripper opening.

## Measured results

Run09 release_stage opened from an earlier verified cap grasp; actual post-release image showed flask on table in front-right of microscope, not on stage. Subsequent recovery descents and jaw-preserving down pointing did not establish opposing body contact; no recovery close was dispatched. Object remains on table; empty arm retreated before parking. recovery_outcome.json records restart requirements.

## Verdict

Do not infer supported placement from a projected overlap, arm load, or proximity to an old pose. Freshly resolve full footprint in depth and actual attachment before release; current single view leaves occluded opposite finger unverified.

## Earlier results and verdicts

- 2026-10-17 (labowner, results): Run09 release_stage image showed flask fall to table front-right of microscope after opening; stage empty. Pre-release image overlap and unclassified load event had been misinterpreted as support. Placement failed, not success.
- 2026-10-17 (labowner, verdict): Do not treat single-view overlap as support proof. Add metric footprint containment with uncertainty and independent image agreement before any future release; preserve actual guards. Reacquire displaced object before retry.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/stage_support_review`).

## Update notes (from the weekly refresh)

- 2026-10-17 (labowner): what (as this caller put it): Release based on a side-view overlap and an unclassified contact-load event.
- 2026-10-18 (review, from a session): (single-view-stage-support-release) rejected: The flask fell onto the table at the microscope's front-right after release; projected overlap had been mistaken for support in depth. Do not use single-view overlap as the release criterion. Use instead: Verify the support footprint and compare expected support arrival with measured load onset while keeping the grip closed..
