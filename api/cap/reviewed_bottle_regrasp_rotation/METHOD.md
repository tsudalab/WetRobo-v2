# reviewed-bottle-regrasp-rotation

**Status: in_use**

entry=cap/cap_rotation/turn_supported_cap.py; one call binds actual per-camera judgment, public angle goal, profile restore and3view snapshot. rewind_empty_wrist.py resets open hand after verified support; TopGrasp reviews current pose and recloses. rotation_journey.py distinguishes ordered object travel from empty resets.

## Measured results

run11 authoritative journey now outbound359.703006deg within original0.5deg tolerance, return47.537003deg. Actual body-corotation and cap attachment reviewed in all3panels; secondary views increasingly cropped, side resolves contact. No independent bottle-angle metrology, subdegree endpoint accepted only under attached encoder assumption. Positive return39.976deg stopped opening-change replan; exact .64-.63 boundary bug fixed without tolerance expansion, next7.561deg reached. Empty resets/pointing changes excluded. Return remains312.463deg.

## Verdict

Continue reverse leg; not complete. Use turn_and_review session API for every loaded turn. Held endpoint stalls need explicit diagnosis and hold confirmation, do not force unnecessary regrasp. Maintain native limits and independently supported release.

## Earlier results and verdicts

- 2026-10-22 (labowner, results): Empty reset47.887deg reached; bottle orientation unchanged in3views. New grip aperture0.6429. Loaded negative partial strokes accumulated83.257deg with visual body co-rotation; full360out/back incomplete. 3degree local toward-down correction succeeded,0.85mm flange residual. Task precision and geometric self-mask failures are separate from native overload.
- 2026-10-22 (labowner, verdict): Use current runtime range, fresh all-camera contact review and explicit support. Do not count empty wrist movement or small alternating bottle strokes as full ordered journey. Relabel actual gripper if false self-obstacle; no broad scene exclusions. Exact bottle angle remains encoder-derived attachment assumption.
- 2026-10-22 (labowner, results): Current run11 outbound205.141002438deg wrist-derived with visually reviewed body co-rotation; return0. Outbound14_4b extended actual q6 to-2.04389rad inside unchanged conservative command bounds, achieved-12.8209959deg then endpoint correction_no_bounded_progress. Release4 independently upright on table; q5 settled1.20653 to1.2015rad. Fixed-jaw5degree downward preview failed numerical axis residual (no motion). Native faults absent; no full continuous360 claimed.
- 2026-10-22 (labowner, verdict): Useful partial rotation and regrasp workflow; repeated cap/self segmentation errors must be inspected in refusal still and corrected only for actual identity. Post-hold settling must precede snapshots. Full out/back incomplete.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/grasp-from-above`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/grasp/grasp_from_above_reviewed_pointing_tolerance/code/`, 1 in `api/grasp/grasp-from-above/code/`.

## Update notes (from the weekly refresh)

- 2026-10-22 (labowner): what (as this caller put it): Public roll_tool_by with supported cap grasp, independently reviewed release, empty rewind and all-camera top regrasp; ordered bottle360out/360back ledger excludes empty wrist motion.
- 2026-10-22 (labowner): what (as this caller put it): Ordered360degree outbound then360degree return using reviewed supported cap turns and empty wrist resets.
