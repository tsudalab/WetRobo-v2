---
name: held-in-wrist
description: EXPERIMENTAL, arm1 trained but not yet reliable on real tasks (2026-12-08) - will a close hold? A classifier of the wrist camera's picture before the close, taught by this bench's own grips (collect.py makes examples with deliberate misses; every grip is in state/grips.jsonl). Read Status before using.
---

# held-in-wrist — will this close hold, by the wrist camera's picture

## Status (2026-12-08 21:30): trained for arm1; right where it was taught, not yet on real tasks

Operator, 2026-12-08: 「持てた時と持てなかった時のwristカメラにおける画像でclassifier作れば？」 and 「掴む動作の直前もあるといいのでは？」

Scores leave one run out at a time (the run being scored was not in the fit):

| arm1, moment | examples | right |
|---|---|---|
| close: collect.py rounds on the right table (one uncapped 50 mL tube, one spot) | 66 | 64 |
| close: closes in the air from past runs (nothing below) | 16 | 16 |
| close: closes at table height from past tasks (lying tube by end or body, 50 mL cap) | 21 | 14 - saying "held" every time gets 13 |
| hover: collect.py rounds only | 66 | 59 |

- Where it was taught it works: in collect.py's pictures the tube fills the top of the frame when the close will
  hold and the bare table shows when it will not.
- On real tasks it does not help yet. Their pictures differ: the tube sits low in the frame (body grasps), a
  50 mL tube's blue cap fills it, the arm's cable crosses it - and four of the misses there looked like a good
  hold (the cap between the pads, then it slid). A finer picture (32x24) or edges did not change this
  (14-15 of 21): the examples lack variety, not the feature.
- Next: collect.py sittings with other things (the 50 mL capped tube, the tube by its body), other spots and
  turns of the tube, so that the hold/miss difference is all that the examples share. arm4 has 8 past examples
  only and no classifier.
- 2026-12-08 21:28-22:07, a mistake to know of: two sittings (15 examples, runs collect-20261208-212811 and
  -214344) closed on a lying culture flask, not the tube. SAM 3 gave the flask for "clear tube" (9 cm long, clear)
  and its mark was used without a look at the picture; the tube itself lay by the arm's base. The examples are
  kept (each close's result is what the jaws said) and say `what: culture flask`. `collect.py --body-mm LO,HI`
  now puts back a thing whose width in the jaws is not the asked one's (a 50 mL tube's body reads 32-33 mm, the
  flask 27-29). With them the arm1 close classifier stands at 103 right of 118.
- `collect_cap.py` (operator: 「普通にキャップの上から掴むときもほしい」): a capped tube standing in a rack, closed on
  from above - on the cap, off its middle, too shallow, too high, beside it. Written and tried once on arm2
  (22:00): the close met nothing. The hand stood over the rack, not the tube: the cameras were 13 mm off for arm2
  (recalibrated after), and point_of had paired a part of the blue rack as the "blue cap" (rays 1.7 mm apart, 7 cm
  from the cap). No cap example exists yet.
- Every grip is written to `state/grips.jsonl` (`hub/motion.py`); `from_grips()` cuts examples from the wrist
  recordings at those times. `train()` gives no number under 30 examples or with fewer than 5 of one kind.
- **Asking a vision-language model instead does not do better (2026-12-10).**
  - Setup: Gemma-4 31B on the lab's RTX PRO 6000, thinking off, saw each of the same arm1 pictures with one
    question ("If the fingers close now, will they hold the object ... or close on nothing? HOLD or MISS"), with
    no training. About 1.2 s a picture.
  - Results against the trained classifier:

    | moment | Gemma right | trained classifier |
    |---|---|---|
    | close | 76 of 118 | 103 of 118 |
    | hover | 54 of 81 | — |
    | the hard part: real-task closes at table height | 13 of 21 | 14 of 21 (saying "held" every time gets 13) |

  - It says MISS far too often. When it says HOLD it is usually right (18 of 21 overall, 7 of 9 at table
    height), but it finds only a third of the closes that held.
  - Conclusion: as a second opinion its HOLD is worth something; as the classifier it is not. The missing piece
    is still varied examples, not a bigger model.

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/see/held-in-wrist")
import held_in_wrist as hiw
got = hiw.will_hold("arm1", when="hover")   # the open hand over the thing, before coming down
got = hiw.will_hold("arm1")                 # the hand down around it, about to close; a new wrist picture (~6 s)
got["ok"]                          # False with "why" while there is no classifier for this arm and moment
got["p"], got["holds"]             # how likely the close is to hold; holds = p over 0.5
got["examples"], got["right_of"]   # what taught it, and its score on runs it had not seen ("41/48")
```

Two moments, two classifiers (operator, 2026-12-08: the picture just before the grasping motion too, to raise
the chance beforehand). A low p over the place: measure the thing again (marks / point_of) before going down
at all. A low p before the close: do not close - a close on nothing pushes the thing (2026-12-08: ten in a row).

## Making examples

```
python3 api/see/held-in-wrist/collect.py arm1 phone5 "clear tube|transparent tube" 60 --spot 0.24,0.10
```

Needs about 12 cm of bare table around the spot on every side (the misses come down 55-110 mm from the thing),
and the wrist cable off the table. One round is about 40 s; each close gives one example for "hover" and one
for "close" (a round has one close, two after a miss).
`hiw.from_grips("arm1", since=..., low_m=0.2)` adds the closes any run made (table height only). `hiw.train("arm1")`
fits and scores.

## What it does not do

- It knows the things it has seen (a clear 50 mL tube lying, a blue cap): another thing needs its own examples.
- It says nothing about height: a hand too high closes over the thing with the thing "between the pads".
- It refuses nothing; it gives a number.

## What depends on this bench

- A wrist camera on the arm (`devices.json` "wrist_of"). Pictures are per arm: each arm has its own classifier
  (`state/held_in_wrist/<arm>/<close|hover>/`).
- Wrist frames arrive every ~6 s here.
