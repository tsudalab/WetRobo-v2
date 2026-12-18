# microscope_stack_roll_capability_check

**Status: interrupted**

Read-only public Arm.plan_tool_roll capability check following operator's photo suggestion to rotate the pictured right finger toward the arm base.

## Measured results

Runtime arm1 driven_joints=[0,1,2,3,4]. Both -10 and +10 degree diagnostic planning inputs refused before geometry/camera/motion because joint6 is excluded. No lease, actuator commands, or registry changes. Measured joint states unchanged. Inputs are capability probes, not measured grasp angles. Historical guarded_tool_roll record contains successful reverse58.527deg and inconsistent responses; runtime profile's welded assertion is not independently established.

## Verdict

Requested gripper-only axial rotation is currently blocked by public API capability configuration. Reconcile verified joint6 capability and supported controller configuration before a roll attempt; do not bypass native refusal. User's proposed orientation remains a grasp hypothesis.

Tried by labowner on 2026-10-17; last updated by labowner 2026-10-17.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/microscope_stack`; left behind: run01/base/frame.npz, run01/base/raw.png, run01/base/upright.png, run01/support_depth/detail.png, run01/support_depth/regions.png, run01/targets_crop.png, run02/aperture/observation/frame.npz, run02/aperture/observation/raw.png, run02/aperture/observation/upright.png, run02/base/frame.npz, run02/base/raw.png, run02/base/upright.png, run02/close-1792205949720384847/er-close-after-1792205953600151641.jpg, run02/close-1792205949720384847/er-close-after-1792205954039198840.jpg, run02/close-1792205949720384847/er-close-before-1792205949744258940.jpg, run02/contact_detail.png, run02/contact_retreat/before.png, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-first.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973-worst.jpg, run02/contact_retreat/sweep/articulated-sweep-1792206741827356973.gif).
Files identical to another record's are not copied; `code/SHARED.json` maps each to where it is: 119 in `api/microscope/side_only_microscope_flask_stack_20261017/code/`, 4 in `api/microscope/microscope_flask_stack_preflight/code/`.

## Update notes (from the weekly refresh)

- 2026-10-17 (review, from a session): (microscope_stack_roll_capability_check) tried: An approximately 2.86° command produced approximately 2.47° measured roll with the other five joints unchanged; the opposite-direction trial produced approximately 2.57°. Trial configuration was restored. Use bounded measured-response trials to distinguish a software exclusion from physical inability to rotate.
