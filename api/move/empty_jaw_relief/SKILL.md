---
name: empty-jaw-relief
description: Find small fixed-jaw pointing alternatives that return an empty gripper inside existing joint bounds, then execute a reviewed candidate through public Cartesian guards.
---

Use when measured settling leaves an empty, open tool just outside a runtime
model joint boundary. Do not enlarge joint limits or alter native guards.
Read current arm facts and calibration readiness first; own lease required.

## Fast start in a new place

1. Inspect all live camera panels. Verify empty fingers, independently supported
   nearby objects, and clearance for a small pointing change at fixed jaw center.
2. Run `move/empty_jaw_relief/plan.py --hub-root HUB --arm ARM --output NEW`.
   It compares sixteen 3/5degree pointing alternatives using runtime geometry and
   bounds. It commands no motion and records every candidate, including failures.
3. Select a valid small alternative with positive driven-joint room. Execute it
   through `carry/bottle_to_front/move_reviewed.py --motion-phase empty_free`
   with a concrete current scene review. Fresh native and articulated sweeps must
   pass. A smaller positive planning buffer needs actual obstacle review.
4. Inspect the returned all-camera snapshot and actual joint feedback. Numerical
   predicted room is not measured recovery. Replan if it did not recover; do not
   repeat an underresolved boundary target blindly.

## Evidence and bench dependencies

2026-10-22 firstbench run11: pure down correction left measured q5 at1.20150rad,
just outside model upper1.2rad. A lateral3degree fixed-jaw candidate predicted
q5=1.15290rad; public move measured1.15947rad, flange residual1.07mm. All3images
showed open fingers and unchanged independently supported bottle. Native check
9.2mm and articulated12.95mm led to an explicitly reviewed8mm buffer; those
values are trial evidence, not defaults or replay targets. No native faults.

A second trial added diagonal alternatives to improve down direction while
retaining joint room: run11/empty_relief6 candidate10 predicted9.300degree
down error and0.02328rad minimum joint room. The public move measured0.45mm
flange residual; subsequent TopGrasp measured9.806degrees down error, improved
from12.148degrees. All3post images confirmed the bottle stayed supported and
the open tool remained above it. Neither trial qualifies a loaded correction.

Entry: `move/empty_jaw_relief/plan.py`. Dependencies are existing
`hub.motion.Arm`, `see/molmo_er_grasp/validate_pose.py`, and the public
reviewed move adapter. Current sampler depends on a nonvertical current tool
axis and axial jaw offset; a degenerate vertical basis is not yet supported.
This is one physical recovery, not cross-bench certification. The initial
candidate search took a few seconds; path checking and physical verification
were separate, and total clean replay time has not been measured.

Run11/empty_relief8b added3degree diagonal alternatives when5degree candidates
ended on the model bound. Candidate14 predicted10.267degrees down error with
0.00925rad joint room. Actual public move left q5=1.18033rad inside1.2rad limit,
and fresh TopGrasp measured10.967degrees down error, improved from12.170degrees.
All3post images showed unchanged self-standing bottle and empty open fingers.
These are measurements from this trial, not coordinates for replay.
