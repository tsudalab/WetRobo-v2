# grasp_from_above_reviewed_roll_direction

**Status: tried**

Reuse existing TopGrasp search-before-action command and forward an optional reviewed axial-roll direction to existing HubAlignmentAdapter; no copied controller or fixed angle.

## Setup

Commit ebbfc16b. Entry grasp/grasp-from-above/scripts/grasp_from_above.py --find-api-query QUERY --face-auto-roll --face-roll-direction {-1,1}; runtime camera, arm and target selections.

## Measured results

79 robot-free tests passed. Actual675 requested+70deg, achieved+2.715deg and native torque5.252Nm stopped roll; marked stalled. Actual676 runtime negative candidate-66.394deg achieved-65.782deg, residual0.612deg, native9.659s. Both returned search, verdicts and images in receipt.json. Body face remains misaligned; no descent, closure or transfer.

## Verdict

Direction forwarding works; physical grasp and ten-second transfer unproven. No promotion. Use integrated search flag without an additional standalone search each attempt.

Tried by labowner on 2026-10-25; last updated by labowner 2026-10-25.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/grasp-from-above`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/grasp/grasp_from_above_reviewed_pointing_tolerance/code/`, 4 in `api/grasp/grasp-from-above/code/`, 2 in `api/grasp/triangulate_and_top_grasp/code/`.
