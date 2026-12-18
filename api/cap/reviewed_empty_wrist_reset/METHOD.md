# reviewed-empty-wrist-reset

**Status: in_use**

Existing rewind_empty_wrist.py uses public measured angle API after independent supported release and empty lift; optional current-mask-reviewed self-labels exclude only actual robot parts while retaining cap/body obstacles. Always returns settled all-camera evidence and excludes reset from bottle journey.

## Measured results

empty_reset11 fresh-sweep refusal after-14.049deg: minimum5.391mm vs5mm+1mm sampling allowance; red obstacle point on actual mounted black finger root. Native label mask inspected. empty_reset11b with explicit finger identity passed sweeps and measured-37.325deg; endpoint underreach. New pose empty_reset12 re-reviewed both returned masks and reached-53.502006deg of-54, profile restored.6 tests passed. Side shows independent self-standing bottle; lastRS frame shows person beside arm, so no next motion dispatched.

## Verdict

Use only after current actual masks are visually verified as robot parts; bottle/cap remain external obstacles. No native torque/tracking/workspace/lease/model-bound changes. Commit eed6fa833, promotion20261022-labowner-30ebf0. Source cap/cap_rotation/rewind_empty_wrist.py; usage cap/reviewed-cap-turn/SKILL.md.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/reviewed-cap-turn`).
