# reviewed-payload-pointing-carry

**Status: in_use**

Entry: microscope/microscope_stack/payload_move.py --axis-reference; carry/carry-reviewed-payload/SKILL.md. Supported source rays with explicit height/padding hypotheses, measured rigid attachment, fresh image/pose gate, native and articulated tool plus payload sweep, then public Cartesian/tool-axis move.

## Measured results

Run09 verified lift, roughly70mm lateral carry and two roughly78mm upward motions with pointing changes, followed by checked near-stage carry. Actual object was retained during those moves. Subsequent release failed; no supported placement demonstrated. Same tool axis did not preserve full payload orientation, and pre-release envelope projection disagreed with observed object by7.24px. Latest bundle accepts reviewed carried part labels through whole-path attached-volume treatment, and jaw_turn_waypoint --down derives downward direction at runtime.

## Verdict

Usable experimental bounded carry adapter, not placement certification. Recheck object attachment and full projection after each move; never turn carried-object ignores into fixture exclusions. Release requires separate supported-placement evidence. No zero-start complete placement replay.

## Earlier results and verdicts

- 2026-10-17 (labowner, results): Run09: verified cap lift,69.4mm lateral carry,78.1mm upward flange movement with about30deg tool pointing change; aperture .3786 and actual image showed flask retained. Next diagonal route refused by native path before movement; diagnosis published. No stage placement yet.
- 2026-10-17 (labowner, verdict): Usable bounded carry with explicit attachment uncertainty; each image must verify retention, and placement requires independent support review.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/carry-reviewed-payload`).

## Update notes (from the weekly refresh)

- 2026-10-17 (labowner): what (as this caller put it): Bounded carry of an image-verified grasp with native tool, articulated and attached-volume checks; optional public pointing changes. Entry microscope/microscope_stack/payload_move.py.
- 2026-10-18 (review, from a session): (reviewed-payload-pointing-carry) interrupted: The flask was lifted approximately 50 mm and carried laterally approximately 70 mm. A requested 100 mm ascent was rejected before motion because maintaining orientation reached a wrist limit; a level pose 40 mm above the destination was outside the workspace. The flask was returned to the table and remained supported after release. Use whole-payload and destination-pose checks before extending a successful grasp into a transfer; this trial did not establish microscope placement.
