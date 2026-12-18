---
name: drill
description: Practise one fixed step of a unit many times on the bench and keep the count - success rate with its 95 % interval, per unit version - so that a step is known by its rate and a change to a unit is judged by the rate before and after it.
---

# drill — the same step, ten times, counted

A task run by an agent is one attempt and takes an hour. What it teaches is written into a unit and then
not tried again: on 2026-12-05, of the changes look-backs had made to units, none had yet been followed
by a success. A drill is how a step gets tried: the same call on the same scene, n times in a few
minutes, each trial scored by something it measured, the count kept under the unit's version.

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/tasks/drill")
import drill

def trial(i):                       # do the step once, under your own lease
    result = my_unit.step(arm, ...)
    return {"ok": result["closed_mm"] > 30, "closed_mm": result["closed_mm"]}     # ok from a measurement

def reset(i, result):               # put the scene back; raise if it cannot be (the run ends there)
    my_unit.release(arm)

out = drill.run("grip_cap_from_above", trial, n=10, unit="cap/grip-cap-from-above", arm="arm1", reset=reset)
out["ok"], out["trials"], out["interval_95"]      # 10 of 10 is 72-100 %, not certainty
```

`python3 drill.py tally` prints every drill's rate per unit version, oldest first; `tally --json` the same
as data. Records: `<hub>/state/drills/<name>.jsonl`, one line per trial with everything the trial returned.

- `ok` must come from a measurement the trial made (where the jaws stopped, a height, a rise), not from
  the step having returned. A trial that raises is a failed trial, its error kept; the drill goes on.
- A drill needs a scene it can put back. If the step changes the scene for good (a cap comes off), drill
  the part before that, or give `reset` the way back.
- `unit` (a folder or `area/unit`) puts the unit's code hash on every trial (tests and documents do not
  count): after a change the tally shows a new row. That is how a look-back's change is judged: drill
  before, change, drill after.
- Units bring their own drill where they can: `touch_height.practise(arm, point_m)`,
  `grip_cap.practise(arm, cap_top_m, cap_diameter_mm)`.

## First drill (2026-12-05)

`touch_table`, arm1, bare right table: 10 of 10 (each touch within 1 mm of the earlier ones; sd 0.43 mm,
span 1.3 mm), 39 s a trial.
