# visual_grasp_direction_alignment

**Status: in_use**

Operator-approved physical orientation adjustment workflow plus portable align-grasp-direction skill and dependency-free image-angle/candidate-ranking Python API. Uses observed object-face/finger lines, runtime model projected changes, checked public pointing/roll adapters, and fresh post-motion visual judgment.

## Setup

Read the skill. Uses existing runtime camera projection/public predictor/guarded motion adapters. Python ranking module has no dependencies; annotation can use inspect-grasp-alignment. Original trial: grasp/grasp_alignment/run01.

## Measured results

2026-10-17 one public move_to pointing adjustment passed native path and articulated sweep. Manual projected difference 21.8569 -> 0.4996 deg; measured pointing tilt 14.3286 deg; FK jaw drift 1.74275 mm. Operator explicitly approved overlay and packaging: 揃っている。この方法をAPI・スキル化して. Twelve offline API tests passed; saved-trial ranking and CLI reproduced the executed candidate. Side camera only, open empty gripper, no grasp, no profile changes.

## Verdict

Shared for visual direction adjustment. Human-reviewed single trial, not autonomous replay certification; manual angle is not subdegree accuracy. Pure wrist roll exceeded short-direction conservative bounds and the long direction had prior stall, so a compatible jaw-preserving pointing tilt was used.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/align-grasp-direction`).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 1 in `api/grasp/projected_grasp_alignment/code/`.

## Update notes (from the weekly refresh)

- 2026-10-18 (review, from a session): (visual_grasp_direction_alignment) in_use: With the shortest axial roll outside the configured range, tilting about 15° from downward reduced the manually measured image-angle difference from approximately 22° to 0.5°. The operator confirmed, "揃っている。この方法をAPI・スキル化して". The shared align-grasp-direction skill and candidate-selection API passed 12 tests and reproduced the selected candidate from saved data. Use for empty-gripper direction adjustment followed by fresh visual review; verify each finger's placement before closing.
