---
name: routes
description: Go somewhere and come back the way you went (mark a pose, later retrace the measured joint path in reverse), keep named routes to an instrument that stays put (the microscope) to replay as taught, and teach a route by hand with the motors off (the person moves the arm, hand and all) and play it back.
---

# routes — the way back, and the same way to a fixed instrument

Two needs the operator named on 2026-12-02:

- **There and back.** `mark` names the arm's pose before it goes in; `back` first returns to where the arm had
  arrived (it may have been pushed while waiting) and then retraces, in reverse, the path the arm really took since
  the mark, read from its own motion records (`state/motion/<arm>-<t>`).
- **The same way to the same fixed thing.** A route is kept by name for an arm and a fixture
  (`site/routes/<arm>/<fixture>/<name>.json`: the joints along the way, who taught it, where the fixture was).
  Saving under an existing name keeps the old version in `history/`.

Putting a thing back works the same way (operator, 2026-12-10, after a bottle was stood back badly): mark right
after lifting, `back` to that mark, then lower it onto the same spot. No new path and no new wrist roll.

## Use

```python
import sys; sys.path.insert(0, "<hub>/api/move/routes")    # or your workspace's move/routes
import routes                                                # `from hub import routes` is this same module
routes.mark("arm1", "pipette_pick", robot)                   # robot: hub.motion.Arm with your lease
...                                                          # go there, do the work
routes.back(robot, "pipette_pick")                           # back along the path the arm took
routes.save_trip("arm1", "inverted_microscope", "stage-centre", "gate", by="labowner")
routes.play(robot, "arm1", "inverted_microscope", "stage-centre", reverse=True)   # in -> out
```

Taught by hand (operator, 2026-12-15: 「私が動かして覚えて欲しい」) - a person shows the arm what to do, gripper included:

```
python3 api/move/routes/hand_teach.py teach arm2 inverted_microscope focus_knob --by labowner   # folds, motors off,
                                           # you move it, back to the fold, Enter: saved with the gripper's openings
python3 api/move/routes/hand_teach.py play  arm2 inverted_microscope focus_knob
```

or `routes.play_taught(robot, "arm2", "inverted_microscope", "focus_knob")` with your lease: streamed stretch by
stretch (94 points in 3 min; point by point took 21 s each), the gripper set where the hand changed it, the wrist
soft while at the fixture, then folded. A wrist roll shown beyond what can be commanded (~169 deg; a hand turns it
further) is shifted down as a whole (`roll_shift_deg`) - fine for what is round, like a knob. `hand_teach.
back_to_can_control(arm, token)` brings back an arm that ignores commands because it was left in its teaching mode.

`python3 api/move/routes/routes.py list [--arm arm1]` lists the kept routes; the hub tool `routes` shows them and an
arm's marks.

A run may keep its marks in its own folder: `routes.MARKS = Path(run) / "marks"` before `mark` (green_reset4 did,
2026-12-11).

## What is known

- Nothing here refuses a move. A route whose fixture moved is shifted by the measured displacement and planned
  again (`play` with `anchor_now`).
- Used by Codex's microtube transfer (green_reset4, 2026-12-11: `mark` after extracting a tube) and written into the
  flask + pipette runner (`back` to `pipette_pick`, not reached on 12-11: the cap stayed on). The first kept route: `arm2 / inverted_microscope / focus_knob`, taught by hand on 2026-12-15 (the focus knob
  turned -34 and -37 deg as shown, no stall, once the roll was shifted -45 deg).
- This was hub/routes.py from 2026-12-02 to 2026-12-11; it became a unit because it is a way of moving that a better
  way may replace (docs/OPERATIONS.md, "What goes in hub/"). Tests: `test_routes.py` (a toy arm, no robot).
