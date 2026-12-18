---
name: wrist-grasp-outcome
description: Keep every close's wrist picture with whether the grasp held, as one labelled set, and train and report a baseline held-versus-empty classifier over it. Reports a probability beside the jaws' width; it never refuses, stops or repeats a motion.
---

# wrist-grasp-outcome — the pictures of the times it held and the times it did not

Under the 2026-12-08 video *Moving a tube to another hole in its rack*
(`tube_to_another_hole_20261208_codex`) a reader in the lab's channel asked:

> 持てた時と持てなかった時のwristカメラにおける画像でclassifier作れば？

They are right that the question "is anything between the pads?" is a question about a
picture. Today it is answered by the jaws' width alone (`hub/motion.py` grip: the jaws
stopped short of empty-closed), and this lab has written down more than once that a width
is not a held object: on 12-07 a grip that held read 39.8 mm against a 34 mm cap, and
widths inside a cap's own band have come from a rack rim and from the tube below the cap.
The wrist camera looks straight down the pads and sees what the fixed cameras cannot.

The classifier could not be trained because nothing was labelling the pictures. `grip_cap`
took wrist pictures at the hover, the touch and before the close, printed their paths, and
a few hours later the offload moved them to the archive with no record of how the attempt
ended. This unit is therefore, in order:

1. **the recorder** — one JSONL row per close, in `<hub>/state/grasp_outcomes/<arm>.jsonl`:
   the pictures with their sha256 and size, what the jaws read, the arm, the member, the
   unit and its version, the label and **where the label came from**;
2. **the labeller** — `confirm()`, appended when the lift, the image review or a person
   settles what the close actually did;
3. **the classifier** — `features` → `fit` → `predict`, with leave-one-day-out `evaluate`
   and the jaws' own score on the same examples, so a model is only worth anything when it
   beats the rule it would stand beside.

## The two rules that decide whether this is worth doing

- **Never train on the jaws' verdict.** A model fitted to `held = the jaws stopped short`
  learns the rule it is meant to improve on, and its accuracy then says nothing. `note()`
  keeps that verdict as the starting label, marked `label_source="jaws at the close"`, and
  `dataset()` leaves those rows out by default (`trust=TRUSTED_SOURCES`: the lift, the image
  review, a person). Use `trust=None` only to score how often the width was right.
- **It reports; it never refuses.** `advise()` returns a probability and a sentence to print
  beside the width. No call here gates, stops, retries or slows a motion — the lab's standing
  rule about checks that can refuse work (AGENTS.md, operator 2026-10-24). A missing wrist
  camera, an unreadable picture or a read-only `state/` leaves the keys out of the result and
  changes nothing else.

## Using it

```python
import sys; sys.path.insert(0, "<hub>/api/grasp/wrist-grasp-outcome")
import wrist_grasp_outcome as outcome

record = outcome.note(arm.name, {"after-close": picture}, held=jaws_held, closed_mm=39.5)
outcome.confirm(record, held=True, label_source="lift", rise_mm=86.5,   # what the lift proved
                pictures={"after-lift": lifted_picture})               # the pads under load, same label
outcome.dataset("arm4", tag="after-lift")                              # that half of the set
outcome.report("arm4")           # how much is labelled, what is still on disk, what it would score
outcome.train("arm4")            # fit + leave-one-day-out score; writes <arm>-model.json beside the rows
outcome.advise(picture, arm="arm4")        # {"held_probability": 0.83, ...} or None when untrained
```

From a shell: `python3 wrist_grasp_outcome.py report --arm arm4`, `... train --arm arm4`,
`... advise PICTURE --arm arm4`.

Already wired, so the set fills by itself:

- `cap/grip-cap-from-above` takes a new `after-close` wrist picture and calls
  `keep_the_close()` at every close — the one that held and the one on nothing alike (the
  empty closes are half the set, and they used to be thrown away).
- `carry/right-bottle-from-reviewed-cap.label_the_lift()` confirms that record after the
  extraction lift, and again with `label_source="image review"` when the reviewer answers
  `held` on the `lifted` receipt. Pass the close's id through the config as `grasp_record`.

## What to do next, in order

1. Run grips and lifts as usual. Each one adds a labelled example at no extra cost; the drill
   (`cap/grip-cap-from-above.practise`) adds ten in a few minutes and labels them from its own
   reset, which is the cheapest way to reach a trainable set.
2. `report()` after each session. **Fetch before the day is out, or fetch from the archive:**
   the pictures leave this disk a few hours after they are written, and
   `fetch_from_the_archive` lists exactly what `archive_fetch` must bring back. The sha256 in
   the row identifies a picture that comes back.
3. Train only when `evaluate` has two days and both answers. Below roughly 30-50 examples a
   leave-one-day-out score is mostly noise — read `interval_95`, not `accuracy`.
4. When the score beats `jaws_agree`, say so with the numbers and keep `advise()` where it is:
   beside the width in the result. Giving it any power to refuse a close is a separate decision
   for a person, and this unit's answer is that it should stay as a report.

## What depends on this bench

- A wrist camera must be registered for the arm (`wrist_of` in the hub's device registry);
  arms without one record nothing. The picture comes from
  `cap/grip-cap-from-above.wrist_picture`, which draws the closing line, the fingertip marks
  and a 10 mm scale on it — those marks are part of the image the model sees, so a change to
  `hub/wristview.py` changes the features. The row keeps the unit version for that reason.
- `CROP = 0.5` assumes the pads meet near the middle of the wrist view. That is this bench's
  mounting, not a measurement: widen it, or pass `crop=`, if the pads sit off centre in the
  pictures. `features` is deliberately crude (24x24 grey cells, each picture scaled by its own
  spread) so that the room's light does not decide the answer — the operator's light runs out
  after 30 minutes and the bench dims.
- Nothing here is portable proof. The labels are of this gripper's pads on this lab's caps and
  tubes; on another bench the set starts again, and `report()` will say so (`examples: 0`).

## Fast start in a new place

`python3 wrist_grasp_outcome.py report` (nothing to set up; it answers with an empty set),
then run the existing grip step — the recording is already inside it. One drill of ten grips
over two days is the smallest thing that can be evaluated at all. Offline tests:
`python3 -m pytest` in this folder (no arm, no hub state, no pictures needed).

## Hindsight — 2026-12-10, written with no arm leased

- Nothing in the lab recorded grasp outcomes against images before this; checked with `grep`
  over the whole workspace (`tasks/drill` counts a measured `ok` but keeps no pictures,
  `grasp/review-grasp-contact` is one attempt's agent review, `carry/flask_cycles/visual_lift`
  tracks a body region after a lift, and only `grip_cap` took wrist pictures at all).
- The offline tests of this unit and of the two units it is wired into could not be executed in
  that session: the sandbox allowed `python3 -m pytest` only, and the interpreter it reaches
  (system python 3.12) has no pytest, while the project's
  `/home/user/miniforge3/envs/robot-test/bin/python` was refused. Run
  `python3 -m pytest` in each of the three folders before trusting any of it on the bench.
