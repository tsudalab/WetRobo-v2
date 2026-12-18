# Offline visual lift verifier — experimental, not a motion authority

`verify_lift.py` makes no hardware or LLM calls. It tracks features inside an
independently reviewed object-region mask, checks forward/backward flow and
appearance, rejects camera movement using background registration, and compares
the observed object motion with the projection of the measured jaw displacement.
It never treats encoder opening or jaw movement as proof of an object lift.

The result schema is `deterministic_visual_lift_v1`. `status` is
`lift_confirmed`, `lift_failed`, or `unknown`; `observed_lift` is respectively
`true`, `false`, or `null`. These names describe image evidence only. No metric
support gap or independent object height is measured. The report must remain
advisory and cannot satisfy a workflow's calibrated lift/support verification
gate or authorize release. Unknown must request better observation or a review.

## Measured result, 2026-10-13

`evaluate.py` evaluates the four recorded lift attempts without supplying labels
to the verifier. The reviewed outcomes were three successful lifts and one empty
grasp. **All four results were unknown.** Although the reviewed pre-close cap
masks supplied 7–15 texture features, zero survived the match into the first
post-close frame under the fixed forward/backward checks. The cap is substantially
occluded by the closed fingers; these pre-close masks are unsuitable as the sole
visual identity evidence during lifting. This experiment did not automate lift
verification or save any LLM calls on the four recordings. No threshold was relaxed
after seeing the labels. This is not a classifier accuracy or generalization claim.

The next usable input needs a freshly reviewed visible region of the flask body
or another camera view that retains object identity during closure and lift.
Tracking several independent body features can reduce accidental finger tracking.
For an autonomous transfer gate it also needs calibrated object/support geometry,
uncertainty and measured separation from the support. A cap-only monocular flow
result cannot supply those quantities. The mask key is configurable with
`--mask-key`; object pixels, colors and robot coordinates are not hardcoded.

## Reproduce

From the workspace root with the robot-test Python environment:

```bash
python experiments/flask_cycles/visual_lift/evaluate.py
python -m unittest discover -s experiments/flask_cycles/visual_lift -p 'test_*.py'
```

`evaluation.json` and the four per-case JSON files retain abstention reasons,
source hashes, background registration measurements and feature counts. Tests
include actual synthetic image translation and camera-motion rejection as well
as occlusion, insufficient projection, divergent motion, NaNs, and missing reverse
flow. No tests or evaluation invoke the robot.
