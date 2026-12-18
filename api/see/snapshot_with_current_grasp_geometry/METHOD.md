# snapshot_with_current_grasp_geometry

**Status: in_use**

Use capture_views.capture_and_grasp_target or --tool-geometry to compose native snapshot_all and clearance.jaw_point in one read-only call. Current arm/camera/geometry state, per-source timestamps, numbers, image links and receipt; no copied lower implementation.

## Setup

Explicit runtime hub_root, arm, output; optional cameras and regions. No fixed pose or session defaults.

## Measured results

Real held-flask observation74 completed in2.60098s. Geometry returned current25mm grasp, jaw(.3317,-.1416,1.1018), three current images. No success claim about grasp or placement follows from geometry alone. Two offline tests pass, including geometry-error image retention. Promoted20261107-labowner-e48f55, shared0791ef76251b685653a2599ce49cce0829f3817a.

## Verdict

Use instead of repeated snapshot_all then grasp_target for current geometry, not target-point grasp planning.

Tried by labowner on 2026-11-07; last updated by labowner 2026-11-07.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp`; left behind: run12_reverse_range/hover_alignment_actual.json).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 234 in `api/see/capture_and_triangulate_reviewed_point/code/`, 418 in `api/models/molmo2_er/code/`, 111 in `api/carry/deterministic_object_transfer_workflow/code/`, 2 in `api/see/capture_and_find_api/code/`, 1 in `api/see/reviewed_robot_self_depth/code/`, 16 in `api/move/guarded_tool_roll/code/`, 10 in `api/grasp/timed_gripper_close/code/`, 1 in `api/contact/bounded_signed_contact_seek/code/`.

## Update notes (from the weekly refresh)

- 2026-11-07 (review, from a session): (snapshot_with_current_grasp_geometry) in_use: Used physically in observations74 and81; observation74 took 2.60098 s. Two offline tests passed. Commit b56f6789 was promoted to shared0791ef76251b685653a2599ce49cce0829f3817a; a later report records promotion20261107-labowner-e48f55. Use instead of manually chaining snapshot and grasp-geometry calls; retain separate timestamps and treat geometry as descriptive rather than proof of contact.
- 2026-11-07 (review, from labowner): (Snapshot with current grasp geometry) Captures all task views and current jaw geometry in one call, preserving separate timestamps and images even if geometry retrieval fails.
