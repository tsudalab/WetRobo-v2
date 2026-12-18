# projected_grasp_alignment

**Status: in_use**

Portable Python API and inspect-grasp-alignment skill: hash-bound manual bottom-face quadrilateral and homologous fingertip endpoints on one original image; unchanged-image SVG overlays and projected angle difference. No hardware motion.

## Setup

Python 3 + Pillow. Use grasp/inspect-grasp-alignment/scripts/grasp_alignment.py or analyze_alignment/write_overlay. Select six points on exact oriented JPEG/PNG. No camera transform, hub or robot dependency.

## Measured results

17 offline tests passed on 2026-10-17; skill metadata validator passed. Historical user photograph rendered and visually inspected: accepted bottom corners plus manually estimated fingertip-edge midpoints give projected difference 20.9144 degrees. Original bytes preserved. Finger landmarks not user-confirmed; no physical grasp validation.

## Verdict

Ready for reusable image annotation and review. Does not infer 3D alignment, contact or grasp success; screen angle is not a wrist-roll command.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/inspect-grasp-alignment`).

## Update notes (from the weekly refresh)

- 2026-10-18 (review, from a session): (projected_grasp_alignment) in_use: The reusable Python API and inspect-grasp-alignment skill were published with 17 passing tests; original images and selected points were retained for correction and recalculation. Use for reviewable image-space direction comparisons; manually selected points and apparent parallelism do not establish contact or depth alignment.
