# reviewed-fixture-pose-approach

**Status: in_use**

Entry microscope/microscope_stack/audit_fixture_pose.py --reference OBS --current OBS --fixture-box ... --output AUDIT; execution through existing move_capture.py --approach-report AUDIT/report.json --candidate0. Skill reach-reviewed-fixture-pose.

## Measured results

run09 operator-selected microscope-stage reference: fixture template matches0.9464/0.9446 at0px shift; intrinsic metadata drift0.24646 focal pixels checked through corner-ray displacement below0.5px. Native and articulated tool checks passed. Actual public move ended ee[0.2844,-0.0509,1.0292], axis[0.73815,-0.67003,0.07873]; side image confirms empty fingers above bare stage. Coordinates are episode evidence only, not portable commands.

## Verdict

Empty approach reproduced under current guards; no loaded-object route or placement claim. Requires same fixture registration and fresh path checks; changed fixture must be remeasured.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/reach-reviewed-fixture-pose`).
