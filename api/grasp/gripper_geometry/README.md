# Gripper geometry repair, 2026-10-10

Update: the operator subsequently authorized table contact for tabletop retrieval.
The prior starting-margin blocker below is resolved by a task-scoped support-plane
policy with live arm-load monitoring, not by treating the table as robot depth.
See `../../contact/tabletop_contact/SKILL.md` and `table_contact.patch`. Live
retreats achieved 48.88 mm and 47.26 mm without a load stop. A descent passed
geometry and stopped on an actual load rise; grasping remains incomplete.

The shared hub now uses measured finger opening for tool-path collision checks,
geometric self-exclusion, current-clearance queries, calibration surface fitting,
and camera overlays. Previously only the overlay included opening; other callers
silently used closed fingers. `tool_parts()` is now the common geometry source.
Path checks also use one RGB-D frame and one measured opening for both the normal
and target-contact clouds. No calibration records, mount angle, collision margin,
torque thresholds or self-exclusion radius were changed.

`hub.patch` contains these changes relative to the previous video-reporting patch.
They are installed in the shared hub source. Newly launched Python runners load
them; an already-running MCP server may retain the old module until reconnection.
The live audit below ran in a new process and reported the measured opening.

## Verification

- `python grasp/gripper_geometry/test_geometry.py`: 4 offline tests pass.
  Covers correct opening geometry, invalid measurements, a collision that the
  closed model misses, shared-frame checks, and measured-open self-exclusion
  retaining an external point.
- `python system/path_refusal_video/test_integration.py`: 4 tests pass;
  updated mocks supply opening and a frozen frame. Rejections still produce
  evidence, and reporting failures do not change the decision.
- `diagnose.py`: read-only live audit, no lease or motion. All joints unchanged.

## Current blocker is table clearance, not confirmed self-depth

Do not generalize the earlier finger-related descent refusal to today's retreat.
The closest pixel of the present 50 mm upward retreat is on the transparent
flask's upper body in RGB. `locate` segments the flask and reports `see_through`.
The exact failed cloud's point is just 0.215 mm above the independently fitted
table plane; it is outside the detected gripper mask. The fitted plane normal
agrees with the arm's registered up direction within 0.186 degrees.

The updated check rejects the initial pose: clearance 19.14 mm with a 20 mm
requirement; final clearance would be 68.07 mm. The minimum is at fraction 0.
The lowest model vertex is 17.75 mm above the fitted table. These are geometric
estimates with calibration/depth uncertainty, not a measurement of real contact.
Another pre-fix frame happened to return 20.3 mm; the fixed-frame audit prevents
confusing such depth variation with a code improvement. Do not retry until a
favorable noisy frame passes or erase the table as self-depth.

The geometry inconsistency is repaired, but this does not authorize the refused
retreat. The current path contract requires margin at the starting pose as well
as along the path and provides no separately validated escape policy. Any such
policy needs its own explicit validation of tool/arm swept clearance, orientation,
tracking and contact, rather than changing this check's margin. Visible overlay
misalignment also still needs administrator measurement before a calibration
change; no offset or mounting angle has been guessed.

Evidence: `audit-1791610801034760343.json`, its `.npz`, `.jpg`, and `.summary.json`.
Video: http://100.64.0.1:8090/analysis/labowner/20261010-143950-path-refused-a2592326.mp4
This is a predicted geometry animation, not actual motion or a physics simulation.

No grasp, safe-retreat replay, or hardware certification is claimed.
