# Image-space grasp direction adjustment

Experiment checked 2026-10-17. `plan_image_roll.py` is a read-only hypothesis
generator using manual original-image landmarks and the accepted camera reference.
It never writes calibration, registry, or commands an actuator. Its optional
pointing search uses the existing public-move predictor and conservative joint
bounds; geometric preflight and fresh observation are separate mandatory steps.
Do not replay a saved candidate from a different scene or measured pose.

`run01` contains a completed physical pointing adjustment, approved by labowner:
“揃っている。この方法をAPI・スキル化して”. Both native path check and articulated sweep passed.
The move used the existing `roll_api/execute_hover_alignment.py` public adapter,
without temporary joint enablement or profile changes. It preserved the jaw
location approximately while tilting the pointing axis about 15 degrees. Pure
axial roll was not dispatched: the short solution exceeded conservative bounds,
and the long direction had previously stalled.

Fresh real-image overlays give approximately 22 degrees before and 0.5 degrees
after, using manually selected corresponding fingertip landmarks. The latter is
not a subdegree accuracy claim. The reusable workflow and ranking API are in
`skills/align-grasp-direction/`. No grasp, descent, or stack was attempted in this trial.

Run `python summarize_trial.py --run run01` to regenerate its evidence summary.
The `demo` directory is the earlier historical-photo annotation, not live evidence.
