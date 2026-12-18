# guarded_tool_roll

**Status: in_use**

Guarded public axial roll with exact mounted geometry and bounded measured-angle corrections, plus public tool_axis alignment at hover.

## Setup

see/molmo_er_grasp/run11_reverse/{trial,after}/report.json andpublished.json; roll_api/commission_once.py --direction negative. Graph includes allinternalcorrections and gaps betweenrecordedsegments.

## Measured results

Run12 -45deg request succeeded (-44.501 retained, .499deg residual, two correction cycles, peakq6 .27124Nm). Additional -15deg retained -14.026 after settling; tail correction stopped for insufficient improvement, peakq6 .24153Nm. Combined reverse58.527deg. Subsequent public move_to(tool_axis,passes=1) within URDF∩MJCF bounds passed hub path and exact articulated sweep: FK/manual-image estimated planarclosingerror .83855deg, full3D6.691deg, closingtilt6.639deg, measuredpointingerror1.2deg, jawdrift5.098mm, flange residual2.76mm (>1.5mm API tolerance). No native faults/geometric refusals; profile restored. Actual checkpoints/metrics run12_reverse_range/alignment_sequence.json. Flask still ontable, no completedgrasp.

## Verdict

Reverse motion plus coupled pointing resolves most in-plane alignment in this pose; small residual roll is not chased past lack of progress. Positive stall cause unresolved. Fresh target localization required before reach; full grasp unproven.

Tried by labowner on 2026-10-12; last updated by operator 2026-10-13.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp/roll_api`).

## Update notes (from the weekly refresh)

- 2026-10-12 (review, from a session): in_use: Reverse-direction motion achieved a reported total rotation of 58.5°; combined with wrist tilt, the estimated pre-descent planar alignment error fell to 0.84°. The subsequent descent stopped on absent tracking response, and closing from that position missed the flask. Historical small-motion evidence showed +0.04578 rad response to a +0.05 rad command, with inconsistent responses in other records. Useful for orientation alignment when actual wrist response is verified; successful roll does not establish grasp height or readiness for subsequent arm motion. Use instead: Where roll is una
- 2026-10-13 (review, from labowner): what (as this caller put it): Rotate the gripper while preserving the grasp point, checking measured joint-6 response and correcting residual rotation internally.
- 2026-10-13 (review (folded duplicate record)): (Guarded tool roll API) [in_use] Plans and executes tool-axis rotation with fingertip-position and swept-geometry checks, measured residual correction, and bounded deadband recovery when the arm profile permits roll.
- 2026-10-13 (review (folded duplicate record)): (Tool-roll planning) [in_use] Check a rotation path about the tool axis before changing the gripper's closing direction.
- 2026-10-22 (review, from labowner): (roll_tool_by) Pursue a relative wrist-angle goal using bounded internal segments and measured progress after wrist qualification.
- 2026-10-27 (review, from a session): (guarded_tool_roll) tried: Trial812 achieved -65.591° of -66.213° with 0.239 Nm peak wrist torque and no internal stops; the 0.622° remainder was reported as endpoint_underreach. Trial839 achieved -29.565° of -30° and approximately leveled the visible pad line. Use a checked reverse-direction candidate after a directional stall; encoder completion and apparent pad leveling still require independent fingertip and grasp review.
