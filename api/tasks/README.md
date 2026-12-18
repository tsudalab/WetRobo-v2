# tasks/ — task definitions and, under proven/, the certified ones

Come here for whole jobs the arm is asked to do from a written prompt alone. Each `*.json` file is one task
definition: the prompt, the arm and camera, a time limit, and what the hub measures to call it a success. The
hub's scheduler replays a task from the zero pose (the arm's fixed starting posture) in a fresh agent session
with nobody helping, and the hub, not the agent, measures the result. A task with enough clean successes is
certified and gets a folder under `proven/` with the prompt that worked, the measured trials and a `SKILL.md`.
One task is certified so far; the two flask tasks are definitions only. This folder holds files rather than unit
folders, so the tables list the definition files and the certified folder.

## Start here

| you want to | use | how |
|---|---|---|
| practise one step n times: its success rate before and after a change | [`drill`](drill) | `drill.run(name, trial, n)` |
| check that the arm, the hub and the scheduler work end to end: go to the zero pose, raise the gripper 50 mm, hold, come back (smoke test, first run on a new setup, nothing needed on the bench) | [`proven/zero_and_lift`](proven/zero_and_lift) | read `prompt.md` (the prompt that worked), then `SKILL.md` |

## All units

| unit | in plain words | state |
|---|---|---|
| [`deterministic_flask_transfer.json`](deterministic_flask_transfer.json) | Task definition: pick up the culture flask lying on the table, carry it about 50 mm, put it down and let go, find it again, pick it up again and carry it back. | unclear: a definition only, not certified; its note says not yet replayed from the zero pose |
| [`drill`](drill) | Repeat one fixed step of a unit n times on the bench, each trial scored by a measurement, and keep the count per unit version (success rate with its 95 % interval). | in use (has `SKILL.md`, tests); first drill 2026-12-05: `touch_table` 10 of 10 on arm1 |
| [`flask_grasp_and_lift.json`](flask_grasp_and_lift.json) | Task definition: find the culture flask lying on the table with the side camera, grasp it, lift it 40 mm and set it back down. | unclear: a definition only, not certified; its note says not yet replayed cleanly |
| [`proven/zero_and_lift`](proven/zero_and_lift) | The certified `zero_and_lift` task: the prompt that worked, the measured trials, the code change and a `SKILL.md` (most of its sections are still an unfilled template). | in use; certified: 3 clean successes in 5 replays from the zero pose |
| [`zero_and_lift.json`](zero_and_lift.json) | Task definition: go to the zero pose, raise the gripper 50 mm, hold, and come back; the smoke test, which needs nothing on the bench. | in use; certified, see `proven/zero_and_lift` |
