# reviewed_stage_flask_unload

**Status: in_use**

Supervised open-side stage unload with unload_phase.py, reviewedPhase, wrist and fixed-camera inspection and stage_reach.py per-arm table projection.

## Setup

Use current accepted camera per arm, existing local table frame, wrist camera and reviewed grasp adapter. Read microscope/microscope_to_table/SKILL.md.

## Measured results

Arm2 closed on the pink cap at 37.5 mm, raised the jaw 20.2 mm before lateral exit, carried at 37.4 mm, opened to 65.6 mm on support and parked. Head and phone5 verified the broad face down. Centre radii from the two base axes were estimated as 237 and 428 mm. Both within the 60–450 mm model ring for 30 mm fingertip height.

## Verdict

One supervised success. Use wrist imagery near the cap and preserve lift height on withdrawal. No automatic replay, cap turning, or tested empty retrace.

Tried by labowner on 2026-12-15; last updated by labowner 2026-12-15.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/microscope/microscope_to_table/unload_1215/method_source`).
