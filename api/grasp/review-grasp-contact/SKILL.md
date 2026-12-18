---
name: review-grasp-contact
description: Review each gripper finger against a target before closing, recover from one-sided contact, and verify a real grasp by lift imagery. Use when line alignment or arm load alone leaves contact uncertain.
---

# Review grasp contact

For the approach, use [reviewed-fixture-contact](../reviewed-fixture-contact/SKILL.md):
Labowner's standing policy permits load-monitored proximity/contact with large fixed
fixtures and intended grasp-target contact. Do not keep delaying merely because
the finger path approaches the microscope or flask. Use the existing public guards,
then reobserve a displaced target. This changes approach planning, not the evidence
needed to claim a grasp or supported placement below.

Use `scripts/contact_review.py::evaluate_contact_review` before a guarded close.
It evaluates explicit image review, not automated contact sensing. Its
`closure_candidate` result is a trial hypothesis, never grasp proof or motion
authority. Runtime pose, own lease, path and actuator guards remain required.

For each finger record `placement` as `beside_target`, `above_target`,
`on_top_or_rim`, `occluded`, or `unknown`, plus a short `evidence` description.
Record whether the target lies in the gap, the pads flank opposing surfaces,
the target moved, and whether a bounded closure trial is justified despite
single-view depth uncertainty. Missing or hidden geometry remains unknown.
Parallel face/finger lines and a global load rise cannot replace these fields.

If one finger is on the top/rim, retain the opening, lift clear, reobserve the
target, correct the gap at constant physical height, and review both fingers
again. Do not slide or rotate under tabletop load. The workspace helper
`grasp/finger_contact_review/shift_after_contact_review.py` implements the
bounded local-image correction through the public guarded motion adapter.

Close over the operator's requested duration through the public API. Compare
opening to the runtime empty baseline, inspect the actual object, then lift
through a checked route. Require the same object to rise in a fresh image before
transfer. Inspect the destination and carried-object route before choosing the
grasp. Empty-tool reachability does not certify loaded placement.

## Fast start in a new place

Read the site's runtime calibration, vertical, tool geometry and guards. Capture
a settled image, review both fingers, and evaluate its JSON before the close:

```bash
python grasp/review-grasp-contact/scripts/contact_review.py \
  --review RUN/contact-review.json --output RUN/contact-decision.json
```

The review JSON uses the fields in `evaluate_contact_review`'s docstring; image
timestamp and SHA-256 bind it to the observation. This short invocation is not
a twenty-second manipulation guarantee; cross-site bring-up has not been timed.
`scripts/bind_review.py --capture RUN/views/report.json --camera side
--interpretation RUN/interpretation.json --output RUN/contact-review.json`
binds a manually reviewed capture without changing its image. The workspace
close adapter accepts `--contact-review` and evaluates it before dispatch.

## Evidence and bench dependencies

On 2026-10-17, run08's corrected closure stopped at opening 0.378571 versus an
empty reference of 0.0014. Actual images verified a 49.568 mm lift and roughly
70 mm lateral carry, then supported return. These are evidence, not reusable
commands. The image judgement used the side camera and visible cap/neck edges;
another view or robot requires new observations. The local image probe failed
its 2 px criterion; only an existing distant-hover exception was used. No stack
or clean zero-start replay was established. The script packages the successful
review criterion; its first live integrated use is subsequent to that trial.

Run09 used the hash-bound review in the guarded close adapter. Both finger
placements were reviewed separately, closure again measured 0.378571, and a
fresh post-lift image showed the flask body off the table. This verifies the
integrated continuation workflow, not a completed microscope placement.
